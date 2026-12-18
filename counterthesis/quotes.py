"""Daily closes for charts and the track record, cached in ``price_cache``.

Real tickers come from Yahoo Finance (split- and dividend-adjusted closes);
sample ``.DEMO`` tickers from the engine's simulated series. One fetch stores
a long span, so most later requests are answered from the cache:

* a range that ends before the day of the last fetch is refreshed once a day
  (adjusted closes move after dividends and splits);
* a range that reaches the day of the last fetch is refreshed after half an
  hour, because that day's bar may have been read while its session traded.

A refresh replaces the whole cached series, so old and newly adjusted values
are never mixed. The service is safe to call from many threads.
"""

from __future__ import annotations

import logging
import math
import sqlite3
import threading
from collections.abc import Callable, Iterable
from datetime import date, datetime, timedelta
from typing import Any

from counterthesis.contracts import DEMO_TICKER_SUFFIX, is_demo_ticker, normalize_ticker, utc_now
from counterthesis.db import Database
from counterthesis.engine_port import EnginePort
from counterthesis.errors import ApiError
from counterthesis.run_store import TIME_FORMAT, parse_time

logger = logging.getLogger(__name__)

Close = tuple[str, float]
Fetcher = Callable[[str, date, date], Iterable[tuple[Any, Any]]]

FRESH_SECONDS = 30 * 60
HISTORY_SECONDS = 24 * 60 * 60
NO_DATA_SECONDS = 15 * 60
MIN_HISTORY_DAYS = 400
PAD_DAYS = 30
VENDOR_TIMEOUT_SECONDS = 10


class QuoteNotFound(ApiError):
    def __init__(self, ticker: str) -> None:
        super().__init__(404, "not_found", f"No price data is available for {ticker}.")


def yfinance_closes(ticker: str, start: date, end: date) -> list[Close]:
    """Adjusted daily closes from Yahoo Finance, ``start`` to ``end`` inclusive."""
    import yfinance  # imported on first use: it is heavy and the app starts without it

    history = yfinance.Ticker(ticker).history(
        start=start.isoformat(),
        end=(end + timedelta(days=1)).isoformat(),  # Yahoo's end is exclusive
        interval="1d",
        auto_adjust=True,
        actions=False,
        timeout=VENDOR_TIMEOUT_SECONDS,
    )
    if history is None or history.empty or "Close" not in history:
        return []
    closes = history["Close"].dropna()
    return [(stamp.date().isoformat(), float(close)) for stamp, close in closes.items()]


class QuoteService:
    def __init__(
        self,
        db: Database,
        engine: EnginePort,
        fetcher: Fetcher | None = None,
        *,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._db = db
        self._engine = engine
        self._fetcher: Fetcher = fetcher or yfinance_closes
        self._clock = clock
        self._guard = threading.Lock()
        self._locks: dict[str, threading.Lock] = {}

    @staticmethod
    def source_of(ticker: str) -> str:
        return "demo" if is_demo_ticker(ticker) else "yfinance"

    def get_closes(self, ticker: str, start: date | str, end: date | str) -> list[Close]:
        """``[(iso_date, close)]`` for ``start <= date <= end``, oldest first.

        Raises :class:`QuoteNotFound` when there is no data for the ticker at
        all; a known ticker with no session in the range gives an empty list.
        """
        ticker = normalize_ticker(ticker)
        now = self._clock()
        first, last = _as_date(start), min(_as_date(end), now.date())
        if first > last:
            return []
        with self._lock_for(ticker):
            meta = self._meta(ticker)
            if meta is None or self._is_stale(meta, first, last, now):
                self._refresh(ticker, first, now, meta)
                meta = self._meta(ticker)
        if meta is None or meta["first_date"] is None:
            raise QuoteNotFound(ticker)
        rows = self._db.query(
            "SELECT date, close FROM price_cache WHERE ticker = ? AND date BETWEEN ? AND ? ORDER BY date",
            (ticker, first.isoformat(), last.isoformat()),
        )
        return [(row["date"], row["close"]) for row in rows]

    def clear_demo(self) -> int:
        """Forget the cached sample prices. Returns the number of closes removed."""
        pattern = f"%{DEMO_TICKER_SUFFIX}"
        with self._db.transaction() as conn:
            removed = conn.execute("DELETE FROM price_cache WHERE ticker LIKE ?", (pattern,)).rowcount
            conn.execute("DELETE FROM price_cache_meta WHERE ticker LIKE ?", (pattern,))
        return removed

    def _lock_for(self, ticker: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(ticker, threading.Lock())

    def _meta(self, ticker: str) -> sqlite3.Row | None:
        return self._db.query_one(
            "SELECT fetched_at, first_date, last_date FROM price_cache_meta WHERE ticker = ?", (ticker,)
        )

    @staticmethod
    def _is_stale(meta: sqlite3.Row, first: date, last: date, now: datetime) -> bool:
        age = (now - parse_time(meta["fetched_at"])).total_seconds()
        if meta["first_date"] is None:
            return age > NO_DATA_SECONDS
        if first.isoformat() < meta["first_date"]:
            return True
        if last.isoformat() >= meta["last_date"]:
            return age > FRESH_SECONDS
        return age > HISTORY_SECONDS

    def _refresh(self, ticker: str, first: date, now: datetime, meta: sqlite3.Row | None) -> None:
        """Fetch one long span ending today and replace the cached series with it."""
        today = now.date()
        cached_from: str | None = meta["first_date"] if meta is not None else None
        has_cache = cached_from is not None
        start = min(first - timedelta(days=PAD_DAYS), today - timedelta(days=MIN_HISTORY_DAYS))
        if cached_from is not None:
            start = min(start, date.fromisoformat(cached_from))
        try:
            points = _clean(self._fetch(ticker, start, today))
        except Exception as exc:
            # The vendor failed in transit; that says nothing about the ticker.
            logger.warning("Price lookup for %s failed (%s)", ticker, type(exc).__name__)
            logger.debug("Price lookup failure", exc_info=True)
            if has_cache:
                return
            raise QuoteNotFound(ticker) from exc
        if not points and has_cache:
            logger.warning("The price source returned nothing for %s; keeping the cached series", ticker)
            return
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM price_cache WHERE ticker = ?", (ticker,))
            conn.executemany(
                "INSERT INTO price_cache (ticker, date, close) VALUES (?, ?, ?)",
                [(ticker, day, close) for day, close in points],
            )
            conn.execute(
                "INSERT INTO price_cache_meta (ticker, fetched_at, first_date, last_date) VALUES (?, ?, ?, ?) "
                "ON CONFLICT (ticker) DO UPDATE SET fetched_at = excluded.fetched_at, "
                "first_date = excluded.first_date, last_date = excluded.last_date",
                (
                    ticker,
                    now.strftime(TIME_FORMAT),
                    start.isoformat() if points else None,
                    today.isoformat() if points else None,
                ),
            )

    def _fetch(self, ticker: str, start: date, end: date) -> Iterable[tuple[Any, Any]]:
        if is_demo_ticker(ticker):
            return self._engine.demo_prices(ticker, start, end)
        return self._fetcher(ticker, start, end)


def _as_date(value: date | str) -> date:
    if isinstance(value, datetime):
        return value.date()
    return value if isinstance(value, date) else date.fromisoformat(value)


def _clean(points: Iterable[tuple[Any, Any]]) -> list[Close]:
    """Sorted, de-duplicated ``(iso_date, close)`` pairs with unusable closes dropped."""
    by_day: dict[str, float] = {}
    for day, close in points:
        iso_day = day.isoformat() if isinstance(day, date) else date.fromisoformat(str(day)[:10]).isoformat()
        value = float(close)
        if math.isfinite(value) and value > 0:
            by_day[iso_day] = value
    return sorted(by_day.items())
