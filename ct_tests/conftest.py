"""Shared fixtures for the Counterthesis test suite.

Kept apart from ``tests/`` (the upstream engine's suite) so the two never
share fixtures. Everything here runs offline: outbound connections to anything
but the local machine are refused, and no test sees the developer's real API
keys, settings or home directory.
"""

from __future__ import annotations

import ipaddress
import os
import socket
import tempfile
from urllib.parse import urlsplit

import pytest

_HOME = tempfile.mkdtemp(prefix="counterthesis-tests-")

# Set before the engine package is imported: its defaults read these.
for _name in list(os.environ):
    if _name.startswith(("TRADINGAGENTS_", "CT_")):
        os.environ.pop(_name)
os.environ["TRADINGAGENTS_RESULTS_DIR"] = os.path.join(_HOME, "engine", "logs")
os.environ["TRADINGAGENTS_CACHE_DIR"] = os.path.join(_HOME, "engine", "cache")
os.environ["TRADINGAGENTS_MEMORY_LOG_PATH"] = os.path.join(_HOME, "engine", "memory", "trading_memory.md")
os.environ["TRADINGAGENTS_NO_UPDATE_CHECK"] = "1"

_KEY_ENV_VARS = (
    "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GOOGLE_API_KEY", "XAI_API_KEY", "DEEPSEEK_API_KEY",
    "DASHSCOPE_API_KEY", "DASHSCOPE_CN_API_KEY", "ZHIPU_API_KEY", "ZHIPU_CN_API_KEY",
    "MINIMAX_API_KEY", "MINIMAX_CN_API_KEY", "OPENROUTER_API_KEY", "MISTRAL_API_KEY",
    "MOONSHOT_API_KEY", "GROQ_API_KEY", "NVIDIA_API_KEY", "AZURE_OPENAI_API_KEY",
    "OPENAI_COMPATIBLE_API_KEY", "ALPHA_VANTAGE_API_KEY", "FRED_API_KEY",
    "SEC_EDGAR_USER_AGENT", "TYPESAFE_API_KEY", "OLLAMA_BASE_URL",
)


def _is_local(host) -> bool:
    if host in ("localhost", "testserver", ""):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


_PROXY_ENV_VARS = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy")


def _is_local_proxy(address) -> bool:
    """A proxy configured on this machine is loopback, yet it forwards to the outside."""
    if not isinstance(address, tuple) or len(address) < 2:
        return False
    for name in _PROXY_ENV_VARS:
        value = os.environ.get(name, "")
        try:
            proxy = urlsplit(value if "://" in value else f"//{value}")
            if proxy.port == address[1] and proxy.hostname and _is_local(proxy.hostname):
                return True
        except ValueError:
            continue
    return False


@pytest.fixture(autouse=True)
def _clean_environment(monkeypatch):
    """No test sees real keys or a developer's CT_* settings."""
    for name in _KEY_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    for name in list(os.environ):
        if name.startswith("CT_"):
            monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def _no_outside_network(monkeypatch):
    """Loopback is allowed (tests start local servers); everything else is refused."""
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex
    real_getaddrinfo = socket.getaddrinfo

    def _host_of(address):
        return address[0] if isinstance(address, tuple) else ""   # unix sockets are local

    def connect(self, address, *args, **kwargs):
        if not _is_local(_host_of(address)) or _is_local_proxy(address):
            raise OSError(f"test tried to reach the network: {address!r}")
        return real_connect(self, address, *args, **kwargs)

    def connect_ex(self, address, *args, **kwargs):
        if not _is_local(_host_of(address)) or _is_local_proxy(address):
            raise OSError(f"test tried to reach the network: {address!r}")
        return real_connect_ex(self, address, *args, **kwargs)

    def getaddrinfo(host, *args, **kwargs):
        if host is not None and not _is_local(host if isinstance(host, str) else host.decode()):
            raise OSError(f"test tried to resolve an outside host: {host!r}")
        return real_getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    try:   # yfinance talks through libcurl, which never touches Python sockets
        from curl_cffi import requests as curl_requests
    except ImportError:
        return

    def refuse(*args, **kwargs):
        raise OSError("test tried to reach the network through curl")

    monkeypatch.setattr(curl_requests.Session, "request", refuse)
    monkeypatch.setattr(curl_requests.AsyncSession, "request", refuse)
