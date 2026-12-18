"""Which ticker symbols this build accepts.

Everything that takes a ticker from a user goes through
:meth:`SymbolRules.clean`, so the seller's block list (``vendor.json``
``symbols.blocked_suffixes``; futures by default) holds for runs, estimates,
price charts and whatever the commercial package adds.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from typing import Any

from counterthesis.contracts import ValidationError, is_demo_ticker, normalize_ticker
from counterthesis.engine_port import EnginePort

logger = logging.getLogger(__name__)

DEFAULT_BLOCKED_SUFFIXES: tuple[str, ...] = ("=F",)
BLOCKED_MESSAGE = "Futures and other commodity-interest symbols are not supported."


def blocked_suffixes_of(vendor: Mapping[str, Any]) -> tuple[str, ...]:
    """The block list in the seller configuration; the default when it is absent or malformed."""
    symbols = vendor.get("symbols")
    configured = symbols.get("blocked_suffixes") if isinstance(symbols, Mapping) else None
    if configured is None:
        return DEFAULT_BLOCKED_SUFFIXES
    if not isinstance(configured, list) or not all(isinstance(item, str) and item.strip() for item in configured):
        logger.warning("Ignoring symbols.blocked_suffixes in vendor.json: it is not a list of suffixes")
        return DEFAULT_BLOCKED_SUFFIXES
    return tuple(dict.fromkeys(item.strip().upper() for item in configured))


class SymbolRules:
    def __init__(self, blocked_suffixes: Sequence[str], engine: EnginePort) -> None:
        self.blocked_suffixes: tuple[str, ...] = tuple(blocked_suffixes)
        self._engine = engine

    def clean(self, value: Any) -> str:
        """The normalised ticker. ``ValidationError`` (field ``ticker``) when it is malformed or blocked."""
        if value is not None and not isinstance(value, str):
            raise ValidationError("ticker", "ticker must be text.")
        ticker = normalize_ticker(value or "")
        # Sample tickers are fictional and never reach a data vendor.
        if self.blocked_suffixes and not is_demo_ticker(ticker):
            # Looked at twice: as typed, and as the symbol the engine would fetch for it.
            for symbol in (ticker, self._engine.market_symbol(ticker)):
                if symbol.upper().endswith(self.blocked_suffixes):
                    raise ValidationError("ticker", BLOCKED_MESSAGE)
        return ticker
