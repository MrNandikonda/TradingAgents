"""Daily closes for the price charts."""

from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Depends

from counterthesis.api.deps import Ctx, JsonObject, require_auth
from counterthesis.contracts import ValidationError, utc_today

router = APIRouter(dependencies=[Depends(require_auth)])

DEFAULT_RANGE_DAYS = 180
MAX_RANGE_DAYS = 3660


@router.get("/quotes/{ticker}", response_model=None)
def get_quotes(ticker: str, ctx: Ctx, start: str | None = None, end: str | None = None) -> JsonObject:
    symbol = ctx.symbols.clean(ticker)
    last = _day(end, "end") or utc_today()
    first = _day(start, "start") or last - timedelta(days=DEFAULT_RANGE_DAYS)
    if first > last:
        raise ValidationError("start", "start cannot be after end.")
    if (last - first).days > MAX_RANGE_DAYS:
        raise ValidationError("start", "Ask for at most ten years of prices at a time.")
    points = ctx.quotes.get_closes(symbol, first, last)
    return {
        "ticker": symbol,
        "points": [{"date": day, "close": close} for day, close in points],
        "source": ctx.quotes.source_of(symbol),
    }


def _day(value: str | None, field: str) -> date | None:
    if value is None or value.strip() == "":
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        raise ValidationError(field, f"{field} must be a date like 2026-12-17.") from None
