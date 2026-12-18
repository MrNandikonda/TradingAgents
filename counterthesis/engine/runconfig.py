"""Build the engine configuration and credentials of one live run."""

from __future__ import annotations

import copy
import os
from datetime import date
from pathlib import Path
from typing import Any, Dict, Optional

from counterthesis.contracts import (
    DATA_KEY_ENV,
    HOLDING_PERIOD_DAYS,
    MAX_DEPTH,
    MIN_DEPTH,
    EngineContext,
    EngineError,
    RunRequest,
)
from counterthesis.engine.catalog import PROVIDER_OPTIONS, is_supported_provider, list_providers

# Tool rounds one analyst may take before it must write its report (the
# engine's default).
MAX_TOOL_ROUNDS = 20
# Steps a graph may take. The main graph needs 5 per debate round plus 4 (29
# at depth 5); an analyst's own graph needs 2 per tool round plus 2 (42), and
# the engine refuses to start unless the limit is above that.
RECURSION_LIMIT = 200

SEC_USER_AGENT_ENV = "SEC_EDGAR_USER_AGENT"
AZURE_ENDPOINT_ENV = "AZURE_OPENAI_ENDPOINT"
AZURE_API_VERSION_ENV = "OPENAI_API_VERSION"

INVALID_REQUEST = "invalid_request"
_DATE_FORMAT = "The analysis date must be a date in the form YYYY-MM-DD."
_ENGINE_MISSING = (
    "The analysis engine (TradingAgents) could not be loaded on this server, so live analyses "
    "cannot run. Sample analyses still work. Check the server log for the import error and "
    "reinstall Counterthesis if needed."
)


def engine_dir(ctx: EngineContext) -> Path:
    """Where the engine keeps its caches, state logs and memory log."""
    return Path(ctx.data_dir) / "engine"


def memory_log_path(ctx: EngineContext) -> Path:
    return engine_dir(ctx) / "memory" / "trading_memory.md"


def trade_day(req: RunRequest) -> date:
    """The analysis date of ``req``. Only the form YYYY-MM-DD is accepted, as the engine expects."""
    try:
        day = date.fromisoformat(req.trade_date)
    except (TypeError, ValueError):
        raise EngineError(INVALID_REQUEST, _DATE_FORMAT) from None
    if day.isoformat() != req.trade_date:
        raise EngineError(INVALID_REQUEST, _DATE_FORMAT)
    return day


def validate_request(req: RunRequest) -> Dict[str, Any]:
    """Check what only the engine can check; returns the provider's catalog entry."""
    if not list_providers():
        raise EngineError("engine_failure", _ENGINE_MISSING)
    trade_day(req)
    if not is_supported_provider(req.provider):
        raise EngineError(
            INVALID_REQUEST,
            f'The model provider "{req.provider}" is not available. Choose a provider from the '
            "list in the run form.",
        )
    provider = next(p for p in list_providers() if p["id"] == req.provider)
    if not req.quick_model.strip() or not req.deep_model.strip():
        raise EngineError(INVALID_REQUEST, "Choose both a quick model and a deep model for the run.")
    if not MIN_DEPTH <= req.depth <= MAX_DEPTH:
        raise EngineError(INVALID_REQUEST, f"Depth must be between {MIN_DEPTH} and {MAX_DEPTH}.")
    endpoint_from_env = req.provider == "azure" and os.environ.get(AZURE_ENDPOINT_ENV)
    if provider["needs_backend_url"] and not (req.backend_url or endpoint_from_env):
        raise EngineError(
            INVALID_REQUEST,
            f"{provider['label']} needs the address of your endpoint (for example "
            "http://localhost:8000/v1). Enter it as the endpoint URL and run again.",
        )
    if req.provider == "azure" and not os.environ.get(AZURE_API_VERSION_ENV):
        raise EngineError(
            INVALID_REQUEST,
            f"Azure OpenAI also needs the {AZURE_API_VERSION_ENV} environment variable (for "
            "example 2025-03-01-preview) set where Counterthesis runs.",
        )
    option = PROVIDER_OPTIONS.get(req.provider)
    if option is not None:
        value = req.options.get(option["key"])
        if value and value not in option["values"]:
            raise EngineError(
                INVALID_REQUEST,
                f"{option['label']} must be one of: {', '.join(option['values'])}.",
            )
    return provider


def build_config(req: RunRequest, ctx: EngineContext) -> Dict[str, Any]:
    """The engine configuration for ``req``: the engine's defaults with the run's choices on top."""
    from tradingagents.default_config import DEFAULT_CONFIG

    root = engine_dir(ctx)
    config: Dict[str, Any] = copy.deepcopy(DEFAULT_CONFIG)
    config.update({
        "llm_provider": req.provider,
        "quick_think_llm": req.quick_model,
        "deep_think_llm": req.deep_model,
        # One provider and one endpoint serve both tiers: the per-tier
        # overrides the engine accepts from the environment are switched off.
        "quick_think_provider": None,
        "deep_think_provider": None,
        "quick_think_backend_url": None,
        "deep_think_backend_url": None,
        "backend_url": req.backend_url or None,
        "max_debate_rounds": req.depth,
        "max_risk_discuss_rounds": req.depth,
        "max_tool_rounds": MAX_TOOL_ROUNDS,
        "max_recur_limit": RECURSION_LIMIT,
        "output_language": req.output_language or "English",
        "results_dir": str(root / "results"),
        "data_cache_dir": str(root / "cache"),
        # Without a path the engine's memory log is inert: nothing is read,
        # settled or stored.
        "memory_log_path": str(memory_log_path(ctx)) if ctx.memory_enabled else None,
        "checkpoint_enabled": False,
        "holding_period_days": HOLDING_PERIOD_DAYS,
        "tool_vendors": {},
    })
    vendors = dict(config.get("data_vendors") or {})
    vendors.update({category: vendor for category, vendor in ctx.data_vendors.items() if vendor})
    config["data_vendors"] = vendors
    option = PROVIDER_OPTIONS.get(req.provider)
    if option is not None and req.options.get(option["key"]):
        config[option["key"]] = req.options[option["key"]]
    return config


def provider_env(provider: Dict[str, Any], ctx: EngineContext) -> Dict[str, Optional[str]]:
    """The environment the engine needs while it builds this provider's clients.

    The key comes from ``ctx`` only. A provider that requires one and has none
    is refused here; an optional key that is absent is unset, so a value left
    in the server's own environment is never picked up by accident.
    """
    key_env = provider["key_env"]
    if key_env is None:
        return {}
    key = ctx.api_keys.get(provider["id"])
    if key:
        return {key_env: key}
    if provider["needs_key"]:
        raise EngineError(
            "missing_api_key",
            f"No API key is saved for {provider['label']}. Add one in Settings, then run again.",
        )
    return {key_env: None}


def data_env(ctx: EngineContext) -> Dict[str, Optional[str]]:
    """The environment the engine's data tools read at call time."""
    env: Dict[str, Optional[str]] = {
        variable: ctx.api_keys[name] for name, variable in DATA_KEY_ENV.items() if ctx.api_keys.get(name)
    }
    if ctx.sec_user_agent:
        env[SEC_USER_AGENT_ENV] = ctx.sec_user_agent
    return env


def budget_of(req: RunRequest) -> Optional[float]:
    """The run's cost cap in USD, when a positive one is set."""
    value = req.options.get("max_cost_usd")
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        cap = float(value)
    except ValueError:
        return None
    return cap if cap > 0 else None

