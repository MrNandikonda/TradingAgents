"""What the engine offers: providers, models and instrument rules.

Provider ids, key variables and model lists come from TradingAgents itself;
only display names and the order are ours. Everything from the engine is
imported inside the functions, so importing this module costs nothing and the
helpers degrade gracefully when the engine cannot be imported.
"""

from __future__ import annotations

import copy
import functools
import logging
from typing import Any, Dict, List, Optional, Tuple

from counterthesis.contracts import ANALYSTS, DEMO_BENCHMARK, is_demo_ticker

logger = logging.getLogger(__name__)

ENGINE_NAME = "TradingAgents"
ENGINE_LICENSE = "Apache-2.0"

PROVIDER_ORDER: Tuple[str, ...] = (
    "openai", "anthropic", "google", "xai", "deepseek", "openrouter", "ollama", "mistral", "groq",
)
# Not offered: "chatgpt" signs in through an interactive browser login, and
# "bedrock" needs an optional package plus AWS credentials outside the key store.
UNSUPPORTED_PROVIDERS = frozenset({"chatgpt", "bedrock"})
# The generic endpoint reads best at the end of the list.
_LAST_PROVIDERS: Tuple[str, ...] = ("openai_compatible",)

_LABELS: Dict[str, str] = {
    "openai": "OpenAI",
    "anthropic": "Anthropic",
    "google": "Google Gemini",
    "xai": "xAI",
    "deepseek": "DeepSeek",
    "openrouter": "OpenRouter",
    "ollama": "Ollama (local models)",
    "mistral": "Mistral",
    "groq": "Groq",
    "azure": "Azure OpenAI",
    "qwen": "Qwen (international)",
    "qwen-cn": "Qwen (China)",
    "glm": "GLM (Z.ai, international)",
    "glm-cn": "GLM (BigModel, China)",
    "minimax": "MiniMax (international)",
    "minimax-cn": "MiniMax (China)",
    "kimi": "Kimi (Moonshot)",
    "nvidia": "NVIDIA NIM",
    "openai_compatible": "OpenAI-compatible endpoint (vLLM, LM Studio, llama.cpp)",
}

# The effort setting each provider takes, with the values the engine's own
# terminal UI offers. The key is the name of the engine config entry and of
# the entry in ``RunRequest.options``.
PROVIDER_OPTIONS: Dict[str, Dict[str, Any]] = {
    "openai": {"key": "openai_reasoning_effort", "label": "Reasoning effort",
               "values": ["low", "medium", "high"]},
    "anthropic": {"key": "anthropic_effort", "label": "Effort",
                  "values": ["low", "medium", "high"]},
    "google": {"key": "google_thinking_level", "label": "Thinking",
               "values": ["minimal", "high"]},
}
OPTION_KEYS: Tuple[str, ...] = tuple(option["key"] for option in PROVIDER_OPTIONS.values())

# Providers that need an endpoint address from the user. Azure's client also
# accepts AZURE_OPENAI_ENDPOINT from the environment.
_ENDPOINT_PROVIDERS = frozenset({"azure"})
_CUSTOM_MODEL_PLACEHOLDER = "custom"
_FALLBACK_BENCHMARK = "SPY"


def provider_label(provider: str) -> str:
    """Display name of a provider id."""
    return _LABELS.get(provider, provider.replace("_", " ").replace("-", " ").title())


def engine_info() -> Dict[str, Optional[str]]:
    """Name, version and licence of the engine. Never raises."""
    version: Optional[str]
    try:
        import tradingagents

        version = str(tradingagents.__version__)
    except Exception:  # noqa: BLE001 - the app must come up without the engine
        version = None
    return {"name": ENGINE_NAME, "version": version, "license": ENGINE_LICENSE}


def provider_key_env(provider: str) -> Optional[str]:
    """The environment variable the engine reads ``provider``'s key from, if any.

    Raises ``KeyError`` for a provider the engine does not know.
    """
    from tradingagents.llm_clients.api_key_env import PROVIDER_API_KEY_ENV

    return PROVIDER_API_KEY_ENV[provider]


def is_supported_provider(provider: str) -> bool:
    """Whether ``provider`` is one Counterthesis can run (see ``list_providers``)."""
    return any(entry["id"] == provider for entry in _providers())


def list_providers() -> List[Dict[str, Any]]:
    """Every provider a run can use, with its models and settings.

    Empty when the engine cannot be imported (sample mode still works).
    """
    return copy.deepcopy(_providers())


@functools.lru_cache(maxsize=1)
def _providers() -> List[Dict[str, Any]]:
    try:
        from tradingagents.llm_clients.api_key_env import PROVIDER_API_KEY_ENV
        from tradingagents.llm_clients.model_catalog import MODEL_OPTIONS
        from tradingagents.llm_clients.openai_client import OPENAI_COMPATIBLE_PROVIDERS
    except Exception as exc:  # noqa: BLE001 - sample mode must survive a broken engine install
        logger.warning("The engine's provider catalog could not be loaded: %s", type(exc).__name__)
        return []

    known = [p for p in PROVIDER_API_KEY_ENV if p not in UNSUPPORTED_PROVIDERS]
    ordered = [p for p in PROVIDER_ORDER if p in known]
    ordered += [p for p in known if p not in ordered and p not in _LAST_PROVIDERS]
    ordered += [p for p in _LAST_PROVIDERS if p in known]

    providers: List[Dict[str, Any]] = []
    for provider in ordered:
        spec = OPENAI_COMPATIBLE_PROVIDERS.get(provider)
        key_env = PROVIDER_API_KEY_ENV[provider]
        key_optional = bool(spec is not None and spec.key_optional)
        tiers = MODEL_OPTIONS.get(provider, {})
        option = PROVIDER_OPTIONS.get(provider)
        providers.append({
            "id": provider,
            "label": provider_label(provider),
            "key_env": key_env,
            "needs_key": key_env is not None and not key_optional,
            "needs_backend_url": bool(spec is not None and spec.require_base_url)
            or provider in _ENDPOINT_PROVIDERS,
            "custom_models": True,
            "default_backend_url": spec.base_url if spec is not None else None,
            "quick_models": _models(tiers.get("quick", ())),
            "deep_models": _models(tiers.get("deep", ())),
            "options": [copy.deepcopy(option)] if option else [],
        })
    return providers


def _models(options: Any) -> List[Dict[str, str]]:
    return [
        {"id": model_id, "label": label}
        for label, model_id in options
        if model_id != _CUSTOM_MODEL_PLACEHOLDER
    ]


def asset_type_of(ticker: str) -> str:
    """``"stock"`` or ``"crypto"``, by the engine's own detection."""
    if is_demo_ticker(ticker):
        return "stock"
    try:
        from cli.prompts import detect_asset_type

        return str(detect_asset_type(ticker).value)
    except Exception as exc:  # noqa: BLE001 - fall back rather than block the caller
        logger.warning("Asset type detection is unavailable (%s); assuming a stock.", type(exc).__name__)
        return "stock"


def analysts_for(ticker: str, requested: Tuple[str, ...]) -> Tuple[str, ...]:
    """The requested analysts that apply to ``ticker``, in canonical order.

    The engine drops the Fundamentals Analyst for crypto pairs. Sample tickers
    keep every requested analyst.
    """
    chosen = tuple(a for a in ANALYSTS if a in set(requested))
    if is_demo_ticker(ticker):
        return chosen
    try:
        from cli.models import AnalystType, AssetType
        from cli.prompts import detect_asset_type, filter_analysts_for_asset_type

        kept = filter_analysts_for_asset_type(
            [AnalystType(a) for a in chosen], AssetType(detect_asset_type(ticker))
        )
        applicable = {str(a.value) for a in kept}
    except Exception as exc:  # noqa: BLE001 - fall back rather than block the caller
        logger.warning("Analyst filtering is unavailable (%s); keeping the selection.", type(exc).__name__)
        return chosen
    return tuple(a for a in chosen if a in applicable)


def benchmark_for(ticker: str) -> str:
    """The index a call on ``ticker`` is measured against."""
    if is_demo_ticker(ticker):
        return DEMO_BENCHMARK
    try:
        from tradingagents.default_config import DEFAULT_CONFIG
        from tradingagents.memory.settlement import resolve_benchmark

        return str(resolve_benchmark(ticker, DEFAULT_CONFIG))
    except Exception as exc:  # noqa: BLE001 - fall back rather than block the caller
        logger.warning("Benchmark lookup is unavailable (%s); using %s.", type(exc).__name__,
                       _FALLBACK_BENCHMARK)
        return _FALLBACK_BENCHMARK
