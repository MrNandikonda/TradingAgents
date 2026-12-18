"""The sample workspace: fictional companies that need no API key."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from counterthesis.api.deps import JsonObject, get_ctx, require_auth
from counterthesis.app_context import AppContext

router = APIRouter(dependencies=[Depends(require_auth)])


@router.post("/demo/seed", response_model=None)
def seed_demo(ctx: AppContext = Depends(get_ctx)) -> JsonObject:
    return ctx.runs.seed_demo()


@router.delete("/demo", response_model=None)
def delete_demo(ctx: AppContext = Depends(get_ctx)) -> JsonObject:
    deleted = ctx.runs.delete_demo()
    ctx.quotes.clear_demo()
    return {"deleted": deleted}
