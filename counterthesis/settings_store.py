"""User settings: typed, validated, persisted as JSON rows in ``settings``.

Six groups are stored (``defaults``, ``budget``, ``runtime``, ``data_vendors``,
custom ``prices`` and ``display``). API keys live encrypted in the secret
store; this module resolves them (stored key first, then the environment
variable) and reports their status without ever exposing a value.
"""

from __future__ import annotations

import json
import math
import os
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import Any

from counterthesis.config import DEFAULT_MAX_CONCURRENT_RUNS, MAX_CONCURRENT_RUNS_LIMIT
from counterthesis.contracts import (
    DATA_KEY_ENV,
    DEFAULT_RATING_VOCABULARY,
    DEPTH_PRESETS,
    RATING_VOCABULARIES,
    ValidationError,
    iso_now,
    normalize_analysts,
    normalize_depth,
)
from counterthesis.db import Database
from counterthesis.engine_port import EnginePort, PriceTable
from counterthesis.errors import not_found, validation_error
from counterthesis.provider_catalog import (
    MAX_MODEL_CHARS,
    ProviderCatalog,
    clean_backend_url,
)
from counterthesis.security import SecretStore, mask_hint

SETTING_GROUPS = ("defaults", "budget", "runtime", "data_vendors", "prices", "display")

# The sentiment analyst (``social``) reads public Reddit and StockTwits posts,
# so a run includes it only when the user asks for it.
DEFAULT_ANALYSTS: tuple[str, ...] = ("market", "news", "fundamentals")

# The engine's data categories and the vendors that can serve each one.
DATA_VENDOR_CHOICES: dict[str, tuple[str, ...]] = {
    "core_stock_apis": ("yfinance", "alpha_vantage"),
    "technical_indicators": ("yfinance", "alpha_vantage"),
    "fundamental_data": ("sec_edgar", "yfinance", "alpha_vantage"),
    "news_data": ("yfinance", "alpha_vantage"),
    "macro_data": ("fred",),
    "prediction_markets": ("polymarket",),
}
DEFAULT_DATA_VENDORS: dict[str, str] = {
    "core_stock_apis": "yfinance",
    "technical_indicators": "yfinance",
    "fundamental_data": "sec_edgar,yfinance",
    "news_data": "yfinance",
    "macro_data": "fred",
    "prediction_markets": "polymarket",
}

DEFAULT_LANGUAGE = "English"
MAX_LANGUAGE_CHARS = 40
MAX_USER_AGENT_CHARS = 200
MAX_KEY_CHARS = 4096
MAX_BUDGET_USD = 100_000.0
MAX_PRICE_PER_MTOK = 100_000.0
MAX_CUSTOM_PRICES = 500


class SettingsStore:
    def __init__(
        self,
        db: Database,
        secrets: SecretStore,
        engine: EnginePort,
        *,
        default_max_concurrent_runs: int = DEFAULT_MAX_CONCURRENT_RUNS,
    ) -> None:
        self._db = db
        self._secrets = secrets
        self._engine = engine
        self._default_max_concurrent_runs = default_max_concurrent_runs

    def catalog(self) -> ProviderCatalog:
        return ProviderCatalog(self._engine.list_providers())

    # -- reading -----------------------------------------------------------

    def defaults(self) -> dict[str, Any]:
        """Run defaults. Until the user saves some, they follow the configured keys."""
        stored = self._load("defaults")
        keys = ("provider", "quick_model", "deep_model", "depth", "analysts", "output_language", "backend_url", "options")
        if all(key in stored for key in keys):
            return {key: stored[key] for key in keys}
        initial = self._initial_defaults(self.catalog())
        return {key: stored.get(key, initial[key]) for key in keys}

    def budget(self) -> dict[str, Any]:
        return {"max_cost_per_run_usd": self._load("budget").get("max_cost_per_run_usd")}

    def runtime(self) -> dict[str, Any]:
        stored = self._load("runtime")
        return {
            "max_concurrent_runs": stored.get("max_concurrent_runs", self._default_max_concurrent_runs),
            "memory_log": stored.get("memory_log", True),
            "sec_user_agent": stored.get("sec_user_agent"),
        }

    def data_vendors(self) -> dict[str, str]:
        stored = self._load("data_vendors")
        return {category: stored.get(category, chain) for category, chain in DEFAULT_DATA_VENDORS.items()}

    def display(self) -> dict[str, Any]:
        stored = self._load("display").get("rating_vocabulary")
        return {"rating_vocabulary": stored if stored in RATING_VOCABULARIES else DEFAULT_RATING_VOCABULARY}

    def rating_vocabulary(self) -> str:
        """How ratings are worded for people: ``verdict`` or ``analyst``."""
        return str(self.display()["rating_vocabulary"])

    def custom_prices(self) -> list[dict[str, Any]]:
        stored = self._db.scalar("SELECT value FROM settings WHERE key = 'prices'")
        return list(json.loads(stored)) if stored else []

    def price_list(self) -> list[dict[str, Any]]:
        """Built-in prices with the user's custom entries laid over them."""
        custom = {(entry["provider"], entry["model"]): entry for entry in self.custom_prices()}
        prices: list[dict[str, Any]] = []
        for builtin in self._engine.builtin_prices():
            override = custom.pop((builtin["provider"], builtin["model"]), None)
            prices.append({**override, "source": "custom"} if override else {**builtin, "source": "builtin"})
        prices.extend({**entry, "source": "custom"} for entry in custom.values())
        return prices

    def price_table(self) -> PriceTable:
        return {
            (entry["provider"], entry["model"]): (float(entry["input_per_mtok"]), float(entry["output_per_mtok"]))
            for entry in self.price_list()
        }

    def get_all(self) -> dict[str, Any]:
        return {
            "defaults": self.defaults(),
            "budget": self.budget(),
            "runtime": self.runtime(),
            "data_vendors": self.data_vendors(),
            "display": self.display(),
            "keys": self.key_statuses(),
            "prices": self.price_list(),
        }

    # -- writing -----------------------------------------------------------

    def update(self, patch: Any) -> dict[str, Any]:
        """Apply a partial update. Nothing is saved unless every part is valid."""
        if not isinstance(patch, Mapping):
            raise validation_error("Send the settings to change as a JSON object.")
        for group in patch:
            if group == "keys":
                raise ValidationError("keys", "API keys are saved one at a time with PUT /api/settings/keys/{name}.")
            if group not in SETTING_GROUPS:
                raise ValidationError(str(group), f"There is no settings group named {group}.")
        cleaners = {
            "defaults": self._clean_defaults,
            "budget": self._clean_budget,
            "runtime": self._clean_runtime,
            "data_vendors": self._clean_data_vendors,
            "prices": self._clean_prices,
            "display": self._clean_display,
        }
        changes = {group: cleaners[group](value) for group, value in patch.items()}
        with self._db.transaction():
            for group, value in changes.items():
                self._db.execute(
                    "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?) "
                    "ON CONFLICT (key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                    (group, json.dumps(value), iso_now()),
                )
        return self.get_all()

    def _clean_defaults(self, patch: Any) -> dict[str, Any]:
        current = self.defaults()
        patch = _group(patch, "defaults", current)
        catalog = self.catalog()
        provider = catalog.require(patch.get("provider", current["provider"]), "defaults.provider")
        switched = provider["id"] != current["provider"]

        def chosen(key: str, for_new_provider: Any) -> Any:
            if key in patch:
                return patch[key]
            return for_new_provider if switched else current[key]

        models = {}
        for tier in ("quick", "deep"):
            key = f"{tier}_model"
            model = chosen(key, catalog.first_model(provider, tier))
            models[key] = catalog.check_model(provider, model, tier, f"defaults.{key}") if model else ""
        with _prefixed("defaults"):
            depth = normalize_depth(patch.get("depth", current["depth"]))
            names = _string_list(patch.get("analysts", current["analysts"]), "analysts")
            if not names:
                raise ValidationError("analysts", "Choose at least one analyst.")
            analysts = list(normalize_analysts(names))
        return {
            "provider": provider["id"],
            **models,
            "depth": depth,
            "analysts": analysts,
            "output_language": clean_language(
                patch.get("output_language", current["output_language"]), "defaults.output_language"
            ),
            "backend_url": clean_backend_url(chosen("backend_url", None), "defaults.backend_url"),
            "options": catalog.clean_options(
                provider, chosen("options", {}), "defaults.options", strict="options" in patch
            ),
        }

    def _clean_budget(self, patch: Any) -> dict[str, Any]:
        current = self.budget()
        patch = _group(patch, "budget", current)
        limit = patch.get("max_cost_per_run_usd", current["max_cost_per_run_usd"])
        if limit is not None:
            limit = _number(limit, "budget.max_cost_per_run_usd", minimum=0.0, maximum=MAX_BUDGET_USD)
            if limit == 0:
                raise ValidationError(
                    "budget.max_cost_per_run_usd", "Enter an amount above zero, or leave it empty for no limit."
                )
        return {"max_cost_per_run_usd": limit}

    def _clean_runtime(self, patch: Any) -> dict[str, Any]:
        current = self.runtime()
        patch = _group(patch, "runtime", current)
        concurrent = patch.get("max_concurrent_runs", current["max_concurrent_runs"])
        if isinstance(concurrent, bool) or not isinstance(concurrent, int) or not 1 <= concurrent <= MAX_CONCURRENT_RUNS_LIMIT:
            raise ValidationError(
                "runtime.max_concurrent_runs",
                f"Choose how many analyses may run at once: a whole number from 1 to {MAX_CONCURRENT_RUNS_LIMIT}.",
            )
        memory_log = patch.get("memory_log", current["memory_log"])
        if not isinstance(memory_log, bool):
            raise ValidationError("runtime.memory_log", "The memory log setting must be true or false.")
        return {
            "max_concurrent_runs": concurrent,
            "memory_log": memory_log,
            "sec_user_agent": _clean_user_agent(patch.get("sec_user_agent", current["sec_user_agent"])),
        }

    def _clean_data_vendors(self, patch: Any) -> dict[str, str]:
        current = self.data_vendors()
        patch = _group(patch, "data_vendors", current)
        return {**current, **{category: _clean_chain(category, chain) for category, chain in patch.items()}}

    def _clean_display(self, patch: Any) -> dict[str, Any]:
        current = self.display()
        patch = _group(patch, "display", current)
        vocabulary = patch.get("rating_vocabulary", current["rating_vocabulary"])
        if not isinstance(vocabulary, str) or vocabulary not in RATING_VOCABULARIES:
            raise ValidationError(
                "display.rating_vocabulary",
                f"Choose how ratings are worded: {' or '.join(RATING_VOCABULARIES)}.",
            )
        return {"rating_vocabulary": vocabulary}

    def _clean_prices(self, entries: Any) -> list[dict[str, Any]]:
        if not isinstance(entries, list):
            raise ValidationError("prices", "Send custom prices as a list of entries.")
        if len(entries) > MAX_CUSTOM_PRICES:
            raise ValidationError("prices", f"At most {MAX_CUSTOM_PRICES} custom prices can be saved.")
        catalog = self.catalog()
        cleaned: dict[tuple[str, str], dict[str, Any]] = {}
        for index, entry in enumerate(entries):
            field = f"prices[{index}]"
            if not isinstance(entry, Mapping):
                raise ValidationError(field, "Each price needs provider, model, input_per_mtok and output_per_mtok.")
            if entry.get("source") == "builtin":
                continue  # an echo of GET /api/settings, not an override
            provider = catalog.require(entry.get("provider"), f"{field}.provider")["id"]
            model = entry.get("model")
            if not isinstance(model, str) or not model.strip() or len(model.strip()) > MAX_MODEL_CHARS:
                raise ValidationError(f"{field}.model", "Enter the model name this price applies to.")
            key = (provider, model.strip())
            if key in cleaned:
                raise ValidationError(field, f"{key[1]} is listed twice; keep one price per model.")
            cleaned[key] = {
                "provider": provider,
                "model": key[1],
                "input_per_mtok": _number(
                    entry.get("input_per_mtok"), f"{field}.input_per_mtok", minimum=0.0, maximum=MAX_PRICE_PER_MTOK
                ),
                "output_per_mtok": _number(
                    entry.get("output_per_mtok"), f"{field}.output_per_mtok", minimum=0.0, maximum=MAX_PRICE_PER_MTOK
                ),
            }
        return list(cleaned.values())

    def _initial_defaults(self, catalog: ProviderCatalog) -> dict[str, Any]:
        provider = self._preferred_provider(catalog)
        return {
            "provider": provider["id"] if provider else "openai",
            "quick_model": catalog.first_model(provider, "quick") if provider else "",
            "deep_model": catalog.first_model(provider, "deep") if provider else "",
            "depth": DEPTH_PRESETS["quick"],
            "analysts": list(DEFAULT_ANALYSTS),
            "output_language": DEFAULT_LANGUAGE,
            "backend_url": None,
            "options": {},
        }

    def _preferred_provider(self, catalog: ProviderCatalog) -> dict[str, Any] | None:
        """The first provider whose key is configured, else OpenAI, else the first listed."""
        providers = catalog.all()
        for provider in providers:
            env = provider.get("key_env")
            if provider.get("needs_key") and env and self._resolve(provider["id"], env)[0] is not None:
                return provider
        return catalog.find("openai") or (providers[0] if providers else None)

    def _load(self, group: str) -> dict[str, Any]:
        stored = self._db.scalar("SELECT value FROM settings WHERE key = ?", (group,))
        return dict(json.loads(stored)) if stored else {}

    # -- keys --------------------------------------------------------------

    def key_names(self) -> dict[str, str]:
        """Key name -> environment variable: providers that take a key, then data vendors."""
        names = {
            str(provider["id"]): str(provider["key_env"])
            for provider in self._engine.list_providers()
            if provider.get("key_env")
        }
        for name, env in DATA_KEY_ENV.items():
            names.setdefault(name, env)
        return names

    def key_statuses(self) -> list[dict[str, Any]]:
        return [self._status(name, env) for name, env in self.key_names().items()]

    def key_status(self, name: str) -> dict[str, Any]:
        return self._status(name, self._env_for(name))

    def resolve_key(self, name: str) -> str | None:
        """The secret itself, for handing to the engine. Never return it to a client."""
        env = self.key_names().get(name)
        return self._resolve(name, env)[0] if env else None

    def resolved_keys(self) -> dict[str, str]:
        resolved = {name: self._resolve(name, env)[0] for name, env in self.key_names().items()}
        return {name: value for name, value in resolved.items() if value is not None}

    def set_key(self, name: str, value: Any) -> dict[str, Any]:
        env = self._env_for(name)
        if not isinstance(value, str) or not value.strip():
            raise ValidationError("value", "Paste the API key.")
        secret = value.strip()
        if len(secret) > MAX_KEY_CHARS or any(ch.isspace() or not ch.isprintable() for ch in secret):
            raise ValidationError("value", "An API key cannot contain spaces or line breaks.")
        self._secrets.set(_secret_name(name), secret)
        return self._status(name, env)

    def delete_key(self, name: str) -> None:
        self._env_for(name)
        self._secrets.delete(_secret_name(name))

    def _env_for(self, name: str) -> str:
        env = self.key_names().get(name)
        if env is None:
            raise not_found(f"There is no API key named {name}.")
        return env

    def _resolve(self, name: str, env: str) -> tuple[str | None, str | None]:
        """``(value, source)`` with the stored key taking precedence over the environment."""
        stored = self._secrets.get(_secret_name(name))
        if stored:
            return stored, "stored"
        from_env = os.environ.get(env, "").strip()
        if from_env:
            return from_env, "env"
        return None, None

    def _status(self, name: str, env: str) -> dict[str, Any]:
        value, source = self._resolve(name, env)
        return {
            "name": name,
            "env": env,
            "configured": value is not None,
            "source": source,
            "hint": mask_hint(value) if value is not None else None,
        }


def _secret_name(name: str) -> str:
    return f"data:{name}" if name in DATA_KEY_ENV else f"provider:{name}"


def clean_language(value: Any, field: str) -> str:
    """A short language name for the reports (``English``, ``日本語``)."""
    if not isinstance(value, str):
        raise ValidationError(field, "Enter a language name such as English or Japanese.")
    text = " ".join(value.split())
    if not text or len(text) > MAX_LANGUAGE_CHARS or not text.isprintable():
        raise ValidationError(field, f"Enter a language name of up to {MAX_LANGUAGE_CHARS} characters.")
    return text


@contextmanager
def _prefixed(group: str) -> Iterator[None]:
    """Re-raise a contracts ``ValidationError`` with its field under ``group``."""
    try:
        yield
    except ValidationError as exc:
        raise ValidationError(f"{group}.{exc.field}", exc.message) from None


def _group(patch: Any, name: str, known: Mapping[str, Any]) -> Mapping[str, Any]:
    if not isinstance(patch, Mapping):
        raise ValidationError(name, f"Send {name} as an object of the fields to change.")
    for key in patch:
        if key not in known:
            raise ValidationError(f"{name}.{key}", f"{name} has no setting named {key}.")
    return patch


def _string_list(value: Any, field: str) -> list[str]:
    if not isinstance(value, (list, tuple)) or not all(isinstance(item, str) for item in value):
        raise ValidationError(field, "Send a list of names.")
    return list(value)


def _number(value: Any, field: str, *, minimum: float, maximum: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValidationError(field, "Enter a number.")
    if not minimum <= value <= maximum:
        raise ValidationError(field, f"Enter a number between {minimum:g} and {maximum:g}.")
    return float(value)


def _clean_user_agent(value: Any) -> str | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    field = "runtime.sec_user_agent"
    if not isinstance(value, str):
        raise ValidationError(field, "Enter a contact string such as: Jane Doe jane@example.com")
    text = " ".join(value.split())
    # The value travels in an HTTP header, so it must be one printable line.
    if len(text) > MAX_USER_AGENT_CHARS or not text.isprintable() or not text.isascii():
        raise ValidationError(
            field, f"Use plain letters, digits and punctuation, up to {MAX_USER_AGENT_CHARS} characters."
        )
    return text


def _clean_chain(category: str, value: Any) -> str:
    field = f"data_vendors.{category}"
    choices = DATA_VENDOR_CHOICES[category]
    if isinstance(value, str):
        parts = value.split(",")
    elif isinstance(value, (list, tuple)) and all(isinstance(item, str) for item in value):
        parts = list(value)
    else:
        raise ValidationError(field, "Send the data sources as a comma-separated list.")
    names = [part.strip().lower() for part in parts if part.strip()]
    if not names:
        raise ValidationError(field, f"Choose at least one data source: {', '.join(choices)}.")
    for name in names:
        if name not in choices:
            raise ValidationError(field, f"{name} cannot serve {category}. Choose from: {', '.join(choices)}.")
    if len(set(names)) != len(names):
        raise ValidationError(field, "List each data source once.")
    return ",".join(names)
