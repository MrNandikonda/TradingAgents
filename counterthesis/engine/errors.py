"""Turn whatever a run raised into an ``EngineError`` a user can act on.

Classification reads the exception chain by class name, HTTP status and
message, so it needs none of the provider SDKs imported. Text taken from the
original error is scrubbed of secrets and shortened before it is shown.
"""

from __future__ import annotations

import re
from typing import Iterable, Iterator, List, Optional, Sequence

from counterthesis.contracts import EngineError

_MAX_DETAIL_CHARS = 200

_AUTH_NAMES = {"AuthenticationError", "PermissionDeniedError", "Unauthenticated", "PermissionDenied",
               "InvalidApiKeyError"}
_RATE_NAMES = {"RateLimitError", "ResourceExhausted", "TooManyRequests"}
_MISSING_NAMES = {"NotFoundError", "NotFound", "ModelNotFoundError"}
_NETWORK_NAMES = {
    "APIConnectionError", "APITimeoutError", "ConnectError", "ConnectTimeout", "ReadTimeout",
    "WriteTimeout", "PoolTimeout", "TimeoutException", "RemoteProtocolError", "ReadError",
    "ConnectionError", "ConnectionRefusedError", "ConnectionResetError", "TimeoutError",
    "Timeout", "gaierror", "SSLError", "ProxyError", "ServiceUnavailable", "DeadlineExceeded",
    "InternalServerError", "OverloadedError",
}
_NO_DATA_NAMES = {"NoMarketDataError"}
_VENDOR_NAMES = {"VendorUnavailableError", "VendorNotConfiguredError", "VendorError",
                 "YFRateLimitError", "YFPricesMissingError", "YFTzMissingError"}
_RECURSION_NAMES = {"GraphRecursionError"}

_AUTH_TEXT = ("api key not valid", "invalid api key", "incorrect api key", "invalid x-api-key",
              "invalid_api_key", "authentication", "unauthorized", "permission denied",
              "api_key_invalid", "not authorized")
_RATE_TEXT = ("rate limit", "rate_limit", "too many requests", "quota", "resource_exhausted",
              "insufficient_quota", "insufficient balance", "credit balance")
_MODEL_TEXT = ("model_not_found", "unknown model", "invalid model", "no such model",
               "does not exist", "is not found", "not found for api version",
               "is not supported", "decommissioned")

# A data vendor's network failure must not read as "the model provider is down".
_DATA_MODULE_PREFIXES = ("tradingagents.dataflows", "yfinance", "curl_cffi", "requests", "urllib")

_SECRET_PATTERNS = (
    (re.compile(r"://[^/\s:@]+:[^/\s@]+@"), "://"),
    (re.compile(r"(?i)([?&](?:key|api[_-]?key|token|access[_-]?token|apikey)=)[^&\s\"']+"), r"\1[redacted]"),
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-]{8,}"), r"\1[redacted]"),
    (re.compile(r"\b(?:sk|pk|rk|xai|gsk)[-_][A-Za-z0-9_\-]{12,}"), "[redacted]"),
    (re.compile(r"\bAIza[A-Za-z0-9_\-]{20,}"), "[redacted]"),
)


def scrub(text: str, secrets: Iterable[str] = ()) -> str:
    """``text`` on one line, without credentials, at most a couple of hundred characters."""
    cleaned = " ".join(str(text).split())
    for secret in secrets:
        if secret and len(secret) >= 4:
            cleaned = cleaned.replace(secret, "[redacted]")
    for pattern, replacement in _SECRET_PATTERNS:
        cleaned = pattern.sub(replacement, cleaned)
    if len(cleaned) > _MAX_DETAIL_CHARS:
        cleaned = cleaned[: _MAX_DETAIL_CHARS - 1].rstrip() + "…"
    return cleaned


def _chain(exc: BaseException) -> Iterator[BaseException]:
    seen = set()
    current: Optional[BaseException] = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        yield current
        current = current.__cause__ or current.__context__


def _status_of(exc: BaseException) -> Optional[int]:
    for source in (exc, getattr(exc, "response", None)):
        for name in ("status_code", "http_status", "status", "code"):
            value = getattr(source, name, None)
            if isinstance(value, int) and not isinstance(value, bool) and 100 <= value <= 599:
                return value
    return None


def _from_data_layer(exc: BaseException) -> bool:
    """Whether ``exc`` came out of a market-data call rather than a model call."""
    if type(exc).__module__.startswith(_DATA_MODULE_PREFIXES):
        return True
    traceback = exc.__traceback__
    while traceback is not None:
        module = traceback.tb_frame.f_globals.get("__name__", "")
        if module.startswith(("tradingagents.dataflows", "yfinance")):
            return True
        traceback = traceback.tb_next
    return False


def _classify(chain: Sequence[BaseException]) -> str:
    names = {cls.__name__ for exc in chain for cls in type(exc).__mro__}
    if names & _RECURSION_NAMES:
        return "recursion"
    if names & _NO_DATA_NAMES:
        return "no_data"
    data_side = any(_from_data_layer(exc) for exc in chain)
    if names & _VENDOR_NAMES:
        return "vendor"
    statuses: List[int] = [s for s in (_status_of(exc) for exc in chain) if s is not None]
    if data_side:
        return "vendor" if names & _NETWORK_NAMES or statuses else "other"
    # A local file error ("Permission denied: ...") says nothing about the provider.
    text = " ".join(str(exc) for exc in chain if not isinstance(exc, OSError)).lower()
    if names & _AUTH_NAMES or any(s in (401, 403) for s in statuses):
        return "auth"
    if names & _RATE_NAMES or 429 in statuses:
        return "rate"
    if names & _MISSING_NAMES or 404 in statuses:
        return "model"
    if any(marker in text for marker in _AUTH_TEXT):
        return "auth"
    if any(marker in text for marker in _RATE_TEXT):
        return "rate"
    if "model" in text and any(marker in text for marker in _MODEL_TEXT):
        return "model"
    if names & _NETWORK_NAMES or any(s == 408 or s >= 500 for s in statuses):
        return "network"
    return "other"


def to_engine_error(
    exc: BaseException,
    *,
    provider_label: str,
    ticker: str,
    models: Sequence[str] = (),
    secrets: Iterable[str] = (),
) -> EngineError:
    """The ``EngineError`` to show for ``exc``.

    ``provider_label`` is the provider's display name, ``models`` the model
    ids of the run and ``secrets`` every credential the run was given (they
    are removed from any text shown).
    """
    chain = list(_chain(exc))
    kind = _classify(chain)
    status = next((s for s in (_status_of(e) for e in chain) if s is not None), None)
    http = f" (HTTP {status})" if status else ""
    model_names = " or ".join(f'"{m}"' for m in dict.fromkeys(m for m in models if m))

    if kind == "auth":
        return EngineError(
            "provider_auth",
            f"{provider_label} rejected the API key{http}. Check the key in Settings: it may be "
            "mistyped, revoked, or not allowed to use this model.",
        )
    if kind == "rate":
        return EngineError(
            "provider_rate_limit",
            f"{provider_label} is rate limiting this key or its quota is used up{http}. Wait a "
            "minute and run again, or check your plan and billing with the provider.",
        )
    if kind == "model":
        subject = f"the model {model_names}" if model_names else "this model"
        return EngineError(
            "model_not_found",
            f"{provider_label} does not offer {subject} to this key{http}. Pick another model, "
            "or check the model id for typos.",
        )
    if kind == "network":
        return EngineError(
            "provider_unreachable",
            f"{provider_label} could not be reached or did not answer in time{http}. Check the "
            "internet connection, and the endpoint address if you set one, then run again.",
        )
    if kind == "no_data":
        return EngineError("data_unavailable", no_data_message(ticker))
    if kind == "vendor":
        return EngineError("data_unavailable", data_source_message(ticker))
    if kind == "recursion":
        return EngineError(
            "engine_failure",
            "The analysis needed more steps than the engine allows and was stopped. Run it "
            "again; if it keeps happening, try a different model.",
        )
    detail = scrub(str(exc), secrets) or "no further detail"
    return EngineError(
        "engine_failure",
        f"The analysis stopped on an unexpected error ({type(exc).__name__}: {detail}). "
        "Run it again; if it keeps failing, try another model or data source.",
    )


def is_data_failure(exc: BaseException) -> bool:
    """Whether ``exc`` came from fetching market data, not from a model call or the engine itself."""
    return _classify(list(_chain(exc))) in ("no_data", "vendor")


def data_source_message(ticker: str) -> str:
    """What to tell the user when the market data source failed, whatever the symbol."""
    return (
        f"Market data for {ticker} could not be fetched: the data source is unreachable, "
        "rate limiting, or not set up. Try again in a few minutes, or choose another data "
        "source in Settings."
    )


def no_data_message(ticker: str, trade_date: Optional[str] = None) -> str:
    """What to tell the user when no price data exists for ``ticker``."""
    when = f" up to {trade_date}" if trade_date else ""
    return (
        f'No price data was found for "{ticker}"{when}. Check the ticker symbol (add the '
        "exchange suffix where one is needed, such as 7203.T or CNC.TO) and the analysis date. "
        "If the symbol is right, the market data source may be having trouble: try again in a "
        "few minutes."
    )
