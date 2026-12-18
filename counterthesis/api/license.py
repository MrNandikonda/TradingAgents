"""The licence of this install. The community edition has none to store."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from starlette.responses import Response

from counterthesis.api.deps import Ctx, JsonBody, JsonObject, require_auth
from counterthesis.contracts import ValidationError

router = APIRouter(dependencies=[Depends(require_auth)])

MAX_KEY_CHARS = 4096


@router.get("/license", response_model=None)
def get_license(ctx: Ctx) -> JsonObject:
    return ctx.gate.state()


@router.post("/license", response_model=None)
def activate_license(body: JsonBody, ctx: Ctx) -> JsonObject:
    key = body.get("key")
    if not isinstance(key, str) or not key.strip() or len(key) > MAX_KEY_CHARS:
        raise ValidationError("key", "Paste the licence key from your purchase email.")
    return ctx.gate.activate(key.strip())


@router.delete("/license", status_code=204, response_model=None)
def remove_license(ctx: Ctx) -> Response:
    ctx.gate.deactivate()
    return Response(status_code=204)
