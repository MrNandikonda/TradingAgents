"""Check that a provider, model and key work, with one tiny model call."""

from __future__ import annotations

import math
import threading
import time
from typing import Any, Dict, List, Optional

from counterthesis.contracts import EngineContext, EngineError, RunRequest
from counterthesis.engine import runconfig
from counterthesis.engine.catalog import provider_label
from counterthesis.engine.envscope import BUILD_LOCK, env_overlay
from counterthesis.engine.errors import scrub, to_engine_error

_PROMPT = "Reply with the single word: ok"
# The SDK enforces the timeout itself. The check waits a little longer than
# that (and never less than a second) before it stops waiting for the call.
_GRACE_S = 3.0
_MIN_WAIT_S = 1.0
_DEFAULT_TIMEOUT_S = 20.0
# Failures whose standard wording already fits a check of the provider.
_PROVIDER_CODES = frozenset({"provider_auth", "provider_rate_limit", "model_not_found", "provider_unreachable"})


def test_provider(
    provider: str,
    model: str,
    api_key: Optional[str],
    backend_url: Optional[str] = None,
    timeout: float = _DEFAULT_TIMEOUT_S,
) -> Dict[str, Any]:
    """Make one small call through the engine's own client factory.

    Returns ``{"ok", "latency_ms", "error"}``. Never raises and never repeats
    the key: any text taken from a provider error is scrubbed of it.
    """
    started = time.monotonic()
    provider, model = str(provider or ""), str(model or "")
    limit = _seconds(timeout)
    label = provider_label(provider)
    outcome: List[Optional[BaseException]] = []

    def call() -> None:
        try:
            _client(provider, model, api_key, backend_url, limit).invoke(_PROMPT)
            outcome.append(None)
        except BaseException as exc:  # noqa: BLE001 - reported, never raised
            outcome.append(exc)

    # The thread only guarantees that a stuck connection cannot hold the caller.
    worker = threading.Thread(target=call, name="ct-test-provider", daemon=True)
    worker.start()
    worker.join(max(_MIN_WAIT_S, limit) + _GRACE_S)
    latency_ms = int((time.monotonic() - started) * 1000)

    if not outcome:
        return _failed(latency_ms, f"{label} did not answer within {math.ceil(limit)} seconds. Check the "
                                   "connection and the endpoint address.")
    error = outcome[0]
    if error is None:
        return {"ok": True, "latency_ms": latency_ms, "error": None}
    if isinstance(error, EngineError):
        return _failed(latency_ms, error.message)
    secrets = [api_key] if api_key else []
    shown = to_engine_error(error, provider_label=label, ticker="", models=(model,), secrets=secrets)
    if shown.code in _PROVIDER_CODES:
        return _failed(latency_ms, shown.message)
    detail = scrub(f"{type(error).__name__}: {error}", secrets)
    return _failed(latency_ms, f"The test call to {label} failed ({detail}). Check the model name and "
                               "the endpoint address.")


# The name starts with "test": keep pytest from collecting it where it is imported.
test_provider.__test__ = False  # type: ignore[attr-defined]


def _failed(latency_ms: int, message: str) -> Dict[str, Any]:
    return {"ok": False, "latency_ms": latency_ms, "error": message}


def _seconds(timeout: Any) -> float:
    """``timeout`` as a positive number of seconds, else the default."""
    try:
        seconds = float(timeout)
    except (TypeError, ValueError):
        return _DEFAULT_TIMEOUT_S
    return seconds if math.isfinite(seconds) and seconds > 0 else _DEFAULT_TIMEOUT_S


def _client(
    provider: str, model: str, api_key: Optional[str], backend_url: Optional[str], timeout: float
) -> Any:
    """The chat model a run with these settings would use, with no retries."""
    if not model.strip():
        raise EngineError(runconfig.INVALID_REQUEST, "Enter the name of the model to test.")

    from counterthesis.engine import testing

    if testing.fake_llm_enabled():
        return testing.scripted_model(model)

    request = RunRequest(
        ticker="TEST", trade_date="2000-01-03", provider=provider, quick_model=model,
        deep_model=model, backend_url=backend_url,
    )
    entry = runconfig.validate_request(request)
    context = EngineContext(data_dir="", api_keys={provider: api_key} if api_key else {})
    key_env = runconfig.provider_env(entry, context)

    from tradingagents.llm_clients.factory import create_llm_client

    with BUILD_LOCK, env_overlay(key_env):
        return create_llm_client(
            provider=provider, model=model, base_url=backend_url or None,
            timeout=timeout, max_retries=0,
        ).get_llm()
