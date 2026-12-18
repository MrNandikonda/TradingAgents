"""Settings, API keys and the provider connection test."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from starlette.responses import Response

from counterthesis.api.deps import Ctx, JsonBody, JsonObject, require_auth
from counterthesis.provider_catalog import clean_backend_url

router = APIRouter(dependencies=[Depends(require_auth)])

REDACTED = "[redacted]"
NO_ANSWER = "The provider did not answer."


@router.get("/settings", response_model=None)
def get_settings(ctx: Ctx) -> JsonObject:
    return ctx.settings.get_all()


@router.put("/settings", response_model=None)
def update_settings(body: JsonBody, ctx: Ctx) -> JsonObject:
    settings = ctx.settings.update(body)
    ctx.runs.kick()  # a higher concurrency limit applies to runs already waiting
    return settings


@router.put("/settings/keys/{name}", response_model=None)
def set_key(name: str, body: JsonBody, ctx: Ctx) -> JsonObject:
    return ctx.settings.set_key(name, body.get("value"))


@router.delete("/settings/keys/{name}", status_code=204, response_model=None)
def delete_key(name: str, ctx: Ctx) -> Response:
    ctx.settings.delete_key(name)
    return Response(status_code=204)


@router.post("/settings/test-provider", response_model=None)
def test_provider(body: JsonBody, ctx: Ctx) -> JsonObject:
    """Make one tiny model call with the saved key and report how it went."""
    catalog = ctx.settings.catalog()
    provider = catalog.require(body.get("provider"))
    defaults = ctx.settings.defaults()
    is_default = provider["id"] == defaults["provider"]
    fallback_model = defaults["quick_model"] if is_default else catalog.first_model(provider, "quick")
    model = catalog.check_model(provider, body.get("model") or fallback_model, "quick", "model")
    backend_url = (
        clean_backend_url(body.get("backend_url") or (defaults["backend_url"] if is_default else None), "backend_url")
        or provider.get("default_backend_url")
        or None
    )
    key = ctx.settings.resolve_key(provider["id"])
    if provider.get("needs_key") and not key:
        return {
            "ok": False,
            "error": f"No API key is saved for {catalog.label(provider)}. Add the key, then test again.",
        }
    result = ctx.engine.test_provider(provider["id"], model, key, backend_url)
    if result.get("ok"):
        return {"ok": True, "latency_ms": int(result.get("latency_ms") or 0)}
    return {"ok": False, "error": _without_secret(str(result.get("error") or NO_ANSWER), key)}


def _without_secret(text: str, secret: str | None) -> str:
    """Provider errors sometimes quote the key they were sent."""
    return text.replace(secret, REDACTED) if secret else text
