"""The listening socket, bound before anything else so a taken port fails fast and clearly."""

from __future__ import annotations

import socket
import sys

from counterthesis import BRAND_NAME
from counterthesis.config import Config


def bind_listener(host: str, port: int) -> socket.socket:
    """A TCP socket bound to ``host:port`` (not yet listening). Raises ``OSError``."""
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    listener = socket.socket(family, socket.SOCK_STREAM)
    try:
        if sys.platform != "win32":
            # On Windows this option would let two servers share the port.
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind((host, port))
    except OSError:
        listener.close()
        raise
    return listener


def describe_address(config: Config) -> str:
    return f"{config.host or 'all interfaces'}, port {config.port}"


def bind_failure(config: Config, exc: OSError) -> str:
    """Why the server cannot listen, and what to do about it."""
    return (
        f"cannot listen on {describe_address(config)}: {exc.strerror or exc}. "
        f"If another program (or another {BRAND_NAME}) is using the port, stop it "
        "or choose another one with --port or CT_PORT."
    )
