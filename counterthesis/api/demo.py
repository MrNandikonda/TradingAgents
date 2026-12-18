"""The sample workspace: fictional companies that need no API key."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from counterthesis.api.deps import Ctx, JsonObject, require_auth

router = APIRouter(dependencies=[Depends(require_auth)])


@router.post("/demo/seed", response_model=None)
def seed_demo(ctx: Ctx) -> JsonObject:
    return ctx.runs.seed_demo()


@router.delete("/demo", response_model=None)
def delete_demo(ctx: Ctx) -> JsonObject:
    deleted = ctx.runs.delete_demo()
    ctx.quotes.clear_demo()
    return {"deleted": deleted}
