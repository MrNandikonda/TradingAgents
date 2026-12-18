"""Mapping of whatever a run raises to the error codes of the contract."""

from __future__ import annotations

import pytest

from counterthesis.contracts import EngineError
from counterthesis.engine.errors import no_data_message, scrub, to_engine_error

KEY = "sk-test-0123456789abcdefghij"


def classify(exc: BaseException, **extra) -> EngineError:
    arguments = {"provider_label": "OpenAI", "ticker": "NVDA", "models": ("quick-m", "deep-m"), "secrets": (KEY,)}
    arguments.update(extra)
    return to_engine_error(exc, **arguments)


def named(name: str, message: str = "failed", module: str = "provider_sdk", **attributes) -> BaseException:
    """An exception whose class has the given name, as a provider SDK would raise."""
    error = type(name, (Exception,), {"__module__": module})(message)
    for attribute, value in attributes.items():
        setattr(error, attribute, value)
    return error


@pytest.mark.parametrize(
    ("exc", "code"),
    [
        (named("AuthenticationError", status_code=401), "provider_auth"),
        (named("PermissionDeniedError", status_code=403), "provider_auth"),
        (named("APIStatusError", status_code=403), "provider_auth"),
        (named("ClientError", "Error code: 400 - API key not valid. Please pass a valid API key."), "provider_auth"),
        (named("RateLimitError", status_code=429), "provider_rate_limit"),
        (named("ResourceExhausted", "429 quota exceeded"), "provider_rate_limit"),
        (named("BadRequestError", "You exceeded your current quota, please check your plan"), "provider_rate_limit"),
        (named("NotFoundError", status_code=404), "model_not_found"),
        (named("BadRequestError", "The model `gpt-9` does not exist or you do not have access to it."), "model_not_found"),
        (named("ValueError", "unknown model: quick-m"), "model_not_found"),
        (named("APIConnectionError", "Connection error."), "provider_unreachable"),
        (named("APITimeoutError", "Request timed out."), "provider_unreachable"),
        (named("InternalServerError", status_code=503), "provider_unreachable"),
        (named("APIStatusError", status_code=529), "provider_unreachable"),
        (ConnectionRefusedError("refused"), "provider_unreachable"),
        (TimeoutError("timed out"), "provider_unreachable"),
        (named("NoMarketDataError", "no rows for XXXX"), "data_unavailable"),
        (named("VendorUnavailableError", "alpha vantage throttled"), "data_unavailable"),
        (named("YFRateLimitError", "Too Many Requests", module="yfinance.exceptions"), "data_unavailable"),
        (named("ConnectionError", "max retries", module="requests.exceptions"), "data_unavailable"),
        (named("HTTPError", "502", module="curl_cffi.requests.errors", status_code=502), "data_unavailable"),
        (named("GraphRecursionError", "Recursion limit of 200 reached"), "engine_failure"),
        (KeyError("final_trade_decision"), "engine_failure"),
        (PermissionError(13, "Permission denied: '/data/engine'"), "engine_failure"),
    ],
)
def test_errors_map_to_contract_codes(exc, code):
    error = classify(exc)
    assert isinstance(error, EngineError)
    assert error.code == code
    assert error.message and KEY not in error.message


def test_the_cause_chain_is_read_not_only_the_outer_error():
    try:
        try:
            raise named("RateLimitError", status_code=429)
        except Exception as inner:
            raise RuntimeError("graph step failed") from inner
    except RuntimeError as outer:
        assert classify(outer).code == "provider_rate_limit"


def test_messages_name_the_provider_the_models_and_the_status():
    assert "Anthropic rejected the API key (HTTP 401)" in classify(
        named("AuthenticationError", status_code=401), provider_label="Anthropic"
    ).message
    missing = classify(named("NotFoundError", status_code=404)).message
    assert '"quick-m" or "deep-m"' in missing and "(HTTP 404)" in missing
    assert "this model" in classify(named("NotFoundError"), models=()).message
    assert '"same"' in classify(named("NotFoundError"), models=("same", "same")).message
    assert classify(named("NoMarketDataError")).message == no_data_message("NVDA")
    assert "NVDA" in classify(named("VendorError")).message


def test_a_data_vendors_auth_or_rate_failure_is_not_blamed_on_the_model_provider():
    throttled = named("HTTPError", "429 Too Many Requests", module="requests.exceptions", status_code=429)
    assert classify(throttled).code == "data_unavailable"


def test_unexpected_errors_keep_a_short_scrubbed_detail():
    error = classify(ValueError(f"bad header Authorization: Bearer {KEY} at https://user:{KEY}@api.example.com/v1?key={KEY}"))
    assert error.code == "engine_failure"
    assert "ValueError" in error.message
    assert KEY not in error.message and "user:" not in error.message

    long = classify(RuntimeError("x" * 5000))
    assert len(long.message) < 400


def test_scrub_removes_credentials_and_keeps_one_short_line():
    text = scrub(
        "GET https://user:pw@host/x?key=AIzaSyA0123456789abcdefghijklmn&x=1\n"
        "Authorization: Bearer abcdefghijklmnop sk-ant-REDACTED gsk_abcdefghijklmnop",
        secrets=("custom-secret-value",),
    )
    assert text == "GET https://host/x?key=[redacted]&x=1 Authorization: Bearer [redacted] [redacted] [redacted]"
    assert scrub("token custom-secret-value here", secrets=("custom-secret-value",)) == "token [redacted] here"
    assert scrub("a short secret abc stays", secrets=("abc",)) == "a short secret abc stays"
    assert len(scrub("y" * 1000)) == 200


def test_no_data_message_helps_the_user_fix_the_symbol():
    message = no_data_message("7203", "2026-12-17")
    assert '"7203"' in message and "up to 2026-12-17" in message and "7203.T" in message
