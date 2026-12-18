"""Scoped changes to the process environment, safe across concurrent runs.

TradingAgents v0.7.1 reads its credentials from environment variables: the
model provider's key when a client is built, and the data vendors' keys
(Alpha Vantage, FRED) and the SEC contact string each time a data tool runs.
Counterthesis keeps keys in its own store and hands them to a run through
``EngineContext``, so a run sets the variables it needs for as long as it
needs them and puts back what was there before.

Overlays may overlap in time (several runs in several threads). A variable
holds the value of the most recent overlay still active, and returns to its
original value when the last overlay holding it ends, so a key never outlives
the runs that used it.
"""

from __future__ import annotations

import os
import threading
from contextlib import contextmanager
from typing import Dict, Iterator, List, Mapping, Optional, Tuple

# Held while the engine builds model clients: the provider's key is in the
# environment only inside it, and the engine writes its process-wide config
# there, so client building is one at a time.
BUILD_LOCK = threading.Lock()

_lock = threading.Lock()
# name -> (value before the first active overlay, [(overlay token, value), ...])
_held: Dict[str, Tuple[Optional[str], List[Tuple[object, Optional[str]]]]] = {}


def _apply(name: str, value: Optional[str]) -> None:
    if value is None:
        os.environ.pop(name, None)
    else:
        os.environ[name] = value


@contextmanager
def env_overlay(values: Mapping[str, Optional[str]]) -> Iterator[None]:
    """Set each variable (``None`` unsets it) until the block ends."""
    token = object()
    with _lock:
        for name, value in values.items():
            if name not in _held:
                _held[name] = (os.environ.get(name), [])
            _held[name][1].append((token, value))
            _apply(name, value)
    try:
        yield
    finally:
        with _lock:
            for name in values:
                original, stack = _held[name]
                stack[:] = [entry for entry in stack if entry[0] is not token]
                if stack:
                    _apply(name, stack[-1][1])
                else:
                    del _held[name]
                    _apply(name, original)
