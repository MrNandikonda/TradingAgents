"""Turn the body of ``POST /api/runs`` into a validated :class:`RunRequest`.

Missing fields fall back to the saved defaults. Unknown fields are ignored so
callers (batches, schedules) can pass their own keys alongside run parameters.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import date
from typing import Any

from counterthesis.contracts import (
    RunRequest,
    ValidationError,
    is_demo_ticker,
    normalize_analysts,
    normalize_depth,
    validate_trade_date,
)
from counterthesis.engine_port import EnginePort
from counterthesis.errors import ApiError, validation_error
from counterthesis.provider_catalog import ProviderCatalog, clean_backend_url
from counterthesis.settings_store import SettingsStore, clean_language
from counterthesis.symbols import SymbolRules

BUDGET_OPTION = "max_cost_usd"


def build_run_request(
    payload: Any,
    settings: SettingsStore,
    engine: EnginePort,
    symbols: SymbolRules,
    *,
    today: date | None = None,
    require_key: bool = True,
) -> RunRequest:
    """Validate ``payload`` and fill it in from the saved defaults.

    ``require_key`` is off for estimates: a cost preview needs no API key.
    Raises ``ValidationError`` / ``ApiError`` with the offending field.
    """
    if not isinstance(payload, Mapping):
        raise validation_error("Send the analysis to run as a JSON object.")
    ticker = symbols.clean(payload.get("ticker"))
    demo = _flag(payload.get("demo"), "demo") or is_demo_ticker(ticker)
    trade_date = validate_trade_date(_optional_text(payload.get("trade_date"), "trade_date"), today)
    defaults = settings.defaults()
    depth = normalize_depth(defaults["depth"] if payload.get("depth") in (None, "") else payload["depth"])
    requested = normalize_analysts(_analysts(payload.get("analysts")) or defaults["analysts"])
    analysts = tuple(engine.analysts_for(ticker, requested))
    if not analysts:
        raise ValidationError("analysts", f"None of the selected analysts applies to {ticker}. Add another analyst.")
    language = (
        defaults["output_language"]
        if payload.get("output_language") in (None, "")
        else clean_language(payload["output_language"], "output_language")
    )
    if demo:
        _check_sample_ticker(ticker, engine)
        return RunRequest(
            ticker=ticker,
            trade_date=trade_date,
            analysts=analysts,
            depth=depth,
            provider=defaults["provider"],
            quick_model=defaults["quick_model"],
            deep_model=defaults["deep_model"],
            output_language=language,
            demo=True,
        )

    catalog = settings.catalog()
    provider = catalog.require(payload.get("provider") or defaults["provider"])
    label = catalog.label(provider)
    is_default = provider["id"] == defaults["provider"]

    def model(tier: str) -> str:
        key = f"{tier}_model"
        fallback = defaults[key] if is_default else catalog.first_model(provider, tier)
        return catalog.check_model(provider, payload.get(key) or fallback, tier, key)

    backend_url = clean_backend_url(
        payload["backend_url"] if payload.get("backend_url") else (defaults["backend_url"] if is_default else None),
        "backend_url",
    )
    if provider.get("needs_backend_url") and not backend_url:
        backend_url = clean_backend_url(provider.get("default_backend_url"), "backend_url")
        if not backend_url:
            raise ValidationError(
                "backend_url", f"{label} needs an endpoint URL. Add it in Settings or send it with the run."
            )
    request = RunRequest(
        ticker=ticker,
        trade_date=trade_date,
        analysts=analysts,
        depth=depth,
        provider=provider["id"],
        quick_model=model("quick"),
        deep_model=model("deep"),
        backend_url=backend_url,
        output_language=language,
        options=_options(payload.get("options"), provider, defaults if is_default else None, settings, catalog),
        demo=False,
    )
    if require_key:
        require_api_key(request, settings, engine)
    return request


def require_api_key(request: RunRequest, settings: SettingsStore, engine: EnginePort) -> None:
    """Raise ``missing_api_key`` when the provider of a live request needs a key and has none."""
    if request.demo:
        return
    catalog = settings.catalog()
    provider = catalog.find(request.provider)
    if provider is None or not provider.get("needs_key") or settings.key_status(provider["id"])["configured"]:
        return
    raise ApiError(
        400,
        "missing_api_key",
        f"No API key is configured for {catalog.label(provider)}. Add one in Settings, or run a sample ticker "
        f"({_sample_hint(engine)}) to see the product without a key.",
        field="provider",
    )


def _options(
    raw: Any,
    provider: Mapping[str, Any],
    defaults: Mapping[str, Any] | None,
    settings: SettingsStore,
    catalog: ProviderCatalog,
) -> dict[str, Any]:
    """Provider options plus the spending cap the engine enforces."""
    requested_cap: float | None = None
    if raw is None:
        options = catalog.clean_options(provider, defaults["options"] if defaults else {}, "options", strict=False)
    else:
        if not isinstance(raw, Mapping):
            raise ValidationError("options", "Options must be an object of option names and values.")
        given = dict(raw)
        requested_cap = _cap(given.pop(BUDGET_OPTION, None))
        options = catalog.clean_options(provider, given, "options", strict=True)
    caps = [cap for cap in (requested_cap, settings.budget()["max_cost_per_run_usd"]) if cap is not None]
    if caps:
        options[BUDGET_OPTION] = min(caps)
    return options


def _cap(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise ValidationError("options", f"{BUDGET_OPTION} must be an amount in US dollars above zero.")
    return float(value)


def _check_sample_ticker(ticker: str, engine: EnginePort) -> None:
    if not is_demo_ticker(ticker):
        return
    known = [str(entry["ticker"]) for entry in engine.demo_tickers()]
    if ticker not in known:
        raise ValidationError("ticker", f"{ticker} is not a sample ticker. The sample tickers are: {', '.join(known)}.")


def _sample_hint(engine: EnginePort) -> str:
    tickers = engine.demo_tickers()
    return str(tickers[0]["ticker"]) if tickers else "one ending in .DEMO"


def _text(value: Any, field: str) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValidationError(field, f"{field} must be text.")
    return value


def _optional_text(value: Any, field: str) -> str | None:
    return None if value is None else _text(value, field)


def _flag(value: Any, field: str) -> bool:
    if value is None:
        return False
    if not isinstance(value, bool):
        raise ValidationError(field, f"{field} must be true or false.")
    return value


def _analysts(value: Any) -> list[str] | None:
    if value is None:
        return None
    if not isinstance(value, (list, tuple)) or not all(isinstance(item, str) for item in value):
        raise ValidationError("analysts", "Send the analysts as a list, for example [\"market\", \"news\"].")
    return list(value)
