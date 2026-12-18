"""Validation built on the provider list the engine publishes.

The engine describes each model provider (its models, whether it needs a key
or an endpoint, its tuning options). Settings and run requests are checked
against that description here, so both give the same answers.
"""

from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional, Sequence
from urllib.parse import urlsplit

from counterthesis.contracts import ValidationError

MAX_MODEL_CHARS = 200
MAX_URL_CHARS = 500
TIERS = ("quick", "deep")


class ProviderCatalog:
    def __init__(self, providers: Sequence[Mapping[str, Any]]) -> None:
        self._providers: Dict[str, Dict[str, Any]] = {str(p["id"]): dict(p) for p in providers}

    def all(self) -> List[Dict[str, Any]]:
        return list(self._providers.values())

    def find(self, provider_id: Any) -> Optional[Dict[str, Any]]:
        return self._providers.get(provider_id.strip()) if isinstance(provider_id, str) else None

    def require(self, provider_id: Any, field: str = "provider") -> Dict[str, Any]:
        provider = self.find(provider_id)
        if provider is None:
            raise ValidationError(field, "Choose one of the model providers listed in Settings.")
        return provider

    @staticmethod
    def label(provider: Mapping[str, Any]) -> str:
        return str(provider.get("label") or provider["id"])

    @staticmethod
    def first_model(provider: Mapping[str, Any], tier: str) -> str:
        models = provider.get(f"{tier}_models") or []
        return str(models[0]["id"]) if models else ""

    def check_model(self, provider: Mapping[str, Any], value: Any, tier: str, field: str) -> str:
        """Return a usable model id for ``tier`` or raise naming ``field``."""
        label = self.label(provider)
        if not isinstance(value, str) or not value.strip():
            raise ValidationError(field, f"Choose a {tier} model for {label}.")
        model = value.strip()
        if len(model) > MAX_MODEL_CHARS or any(ch.isspace() or not ch.isprintable() for ch in model):
            raise ValidationError(field, "A model name cannot contain spaces and is at most 200 characters.")
        if not provider.get("custom_models"):
            known = {str(m["id"]) for tier_name in TIERS for m in provider.get(f"{tier_name}_models") or []}
            if model not in known:
                raise ValidationError(field, f"{model} is not a model offered for {label}. Choose one from the list.")
        return model

    def clean_options(
        self, provider: Mapping[str, Any], options: Any, field: str, *, strict: bool
    ) -> Dict[str, Any]:
        """Keep the options this provider understands.

        ``strict`` rejects anything else (input the user just typed); when it
        is off, stale saved options are dropped silently instead.
        """
        if options is None:
            return {}
        if not isinstance(options, Mapping):
            raise ValidationError(field, "Options must be an object of option names and values.")
        allowed = {str(option["key"]): list(option.get("values") or []) for option in provider.get("options") or []}
        cleaned: Dict[str, Any] = {}
        for key, value in options.items():
            if key not in allowed:
                if strict:
                    raise ValidationError(field, f"{self.label(provider)} has no option named {key}.")
                continue
            if value is None or value == "":
                continue
            if allowed[key] and value not in allowed[key]:
                if strict:
                    choices = ", ".join(str(choice) for choice in allowed[key])
                    raise ValidationError(field, f"{key} must be one of: {choices}.")
                continue
            cleaned[str(key)] = value
        return cleaned


def clean_backend_url(value: Any, field: str) -> Optional[str]:
    """Return a trimmed http(s) endpoint URL, ``None`` for blank input."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if not isinstance(value, str) or len(value) > MAX_URL_CHARS:
        raise ValidationError(field, "The endpoint must be an http:// or https:// URL.")
    url = value.strip()
    try:
        parts = urlsplit(url)
        usable = parts.scheme in ("http", "https") and bool(parts.hostname) and parts.port != 0
    except ValueError:
        usable = False
    if not usable or any(ch.isspace() or not ch.isprintable() for ch in url):
        raise ValidationError(field, "The endpoint must be an http:// or https:// URL.")
    if parts.username or parts.password:
        # The URL is stored and shown as typed (settings, run details, exports).
        raise ValidationError(
            field, "Leave user names and passwords out of the endpoint URL. Save the API key in Settings instead."
        )
    return url
