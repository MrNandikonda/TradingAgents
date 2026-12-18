"""Runs: create, list, read, annotate, cancel, delete, follow, export, estimate."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Body, Depends, Query, Request
from starlette.concurrency import run_in_threadpool
from starlette.responses import Response, StreamingResponse

from counterthesis.api.auth import TOKEN, Caller
from counterthesis.api.deps import JsonObject, get_ctx, require_auth
from counterthesis.api.events import (
    SSE_HEADERS,
    SSE_MEDIA_TYPE,
    parse_after,
    parse_last_event_id,
    read_progress,
    stream_run_events,
)
from counterthesis.app_context import AppContext
from counterthesis.contracts import TERMINAL_STATUSES, ValidationError
from counterthesis.errors import not_found, pro_required, validation_error
from counterthesis.exports import GATED_FORMATS, export_filename

router = APIRouter(dependencies=[Depends(require_auth)])

EDITABLE_FIELDS = ("note", "pinned")


@router.post("/runs", status_code=201, response_model=None)
def create_run(
    body: JsonObject = Body(...),
    ctx: AppContext = Depends(get_ctx),
    caller: Caller = Depends(require_auth),
) -> JsonObject:
    return ctx.runs.create_run(body, source="api" if caller.kind == TOKEN else "manual")


@router.get("/runs", response_model=None)
def list_runs(
    limit: int = 50,
    offset: int = 0,
    ticker: Optional[str] = None,
    status: Optional[str] = None,
    rating: Optional[str] = None,
    is_demo: Optional[bool] = None,
    q: Optional[str] = None,
    batch_id: Optional[str] = None,
    ctx: AppContext = Depends(get_ctx),
) -> JsonObject:
    return ctx.runs.list(
        limit=limit,
        offset=offset,
        ticker=ticker or None,
        status=status or None,
        rating=rating or None,
        is_demo=is_demo,
        q=q or None,
        batch_id=batch_id or None,
    )


@router.post("/runs/estimate", response_model=None)
def estimate_run(body: JsonObject = Body(...), ctx: AppContext = Depends(get_ctx)) -> JsonObject:
    request = ctx.runs.build_request(body, require_key=False)
    return ctx.engine.estimate_run_cost(request, ctx.settings.price_table(), ctx.runs.cost_history(request))


@router.get("/runs/{run_id}", response_model=None)
def get_run(run_id: str, ctx: AppContext = Depends(get_ctx)) -> JsonObject:
    return ctx.runs.get(run_id)


@router.patch("/runs/{run_id}", response_model=None)
def update_run(run_id: str, body: JsonObject = Body(...), ctx: AppContext = Depends(get_ctx)) -> JsonObject:
    for key in body:
        if key not in EDITABLE_FIELDS:
            raise ValidationError(str(key), "Only the note and the pin of an analysis can be changed.")
    note, pinned = body.get("note"), body.get("pinned")
    if note is None and pinned is None:
        raise validation_error("Send note, pinned or both.")
    return ctx.runs.update(run_id, note=note, pinned=pinned)


@router.post("/runs/{run_id}/cancel", status_code=202, response_model=None)
def cancel_run(run_id: str, ctx: AppContext = Depends(get_ctx)) -> JsonObject:
    return ctx.runs.cancel(run_id)


@router.delete("/runs/{run_id}", status_code=204, response_model=None)
def delete_run(run_id: str, ctx: AppContext = Depends(get_ctx)) -> Response:
    ctx.runs.delete(run_id)
    return Response(status_code=204)


@router.get("/runs/{run_id}/events", response_model=None)
async def follow_run(
    run_id: str,
    request: Request,
    after: Optional[str] = None,
    ctx: AppContext = Depends(get_ctx),
) -> Response:
    cursor = max(parse_after(after), parse_last_event_id(request.headers.get("last-event-id")))
    status, waiting = await run_in_threadpool(read_progress, ctx.runs, run_id, cursor, 1)
    if status is None:
        raise not_found("There is no analysis with this id.")
    if status in TERMINAL_STATUSES and not waiting:
        # Everything has been delivered. 204 tells an EventSource to stop reconnecting.
        return Response(status_code=204)
    return StreamingResponse(
        stream_run_events(ctx.runs, run_id, cursor), media_type=SSE_MEDIA_TYPE, headers=SSE_HEADERS
    )


@router.get("/runs/{run_id}/export", response_model=None)
def export_run(
    run_id: str,
    export_format: str = Query("md", alias="format"),
    ctx: AppContext = Depends(get_ctx),
) -> Response:
    name = export_format.strip().lower()
    feature = GATED_FORMATS.get(name)
    if feature is not None and not ctx.gate.allows(feature):
        raise pro_required(feature)
    exporter = ctx.exporters.get(name)
    if exporter is None:
        raise ValidationError("format", f"Choose an export format: {', '.join(sorted(ctx.exporters))}.")
    run = ctx.runs.get(run_id)
    export = exporter(run)
    filename = export_filename(run, export.extension)
    return Response(
        export.content,
        media_type=export.media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
