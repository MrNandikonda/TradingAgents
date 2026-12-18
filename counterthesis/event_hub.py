"""Wakes event-stream subscribers when a run has news.

Worker threads call :meth:`EventHub.notify`; each subscriber is an SSE
response running on the asyncio loop. The hub carries no event data: a woken
subscriber reads what it has not sent yet from the database, so a slow or dead
subscriber costs a worker nothing and can never fall out of order.
"""

from __future__ import annotations

import asyncio
import threading
from typing import Dict, Optional, Set


class Subscription:
    def __init__(self, run_id: str, loop: asyncio.AbstractEventLoop) -> None:
        self.run_id = run_id
        self._loop = loop
        self._event = asyncio.Event()
        self._lock = threading.Lock()
        self._scheduled = False

    def wake(self) -> bool:
        """Signal the subscriber from any thread. False when its loop is gone."""
        with self._lock:
            if self._scheduled:
                return True
            self._scheduled = True
        try:
            self._loop.call_soon_threadsafe(self._fire)
        except RuntimeError:
            return False
        return True

    def _fire(self) -> None:
        with self._lock:
            self._scheduled = False
        self._event.set()

    def clear(self) -> None:
        self._event.clear()

    async def wait(self, timeout: float) -> bool:
        """Wait to be woken; False when ``timeout`` seconds pass first."""
        try:
            await asyncio.wait_for(self._event.wait(), timeout)
        except asyncio.TimeoutError:
            return False
        return True


class EventHub:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscriptions: Dict[str, Set[Subscription]] = {}
        self._closed = False

    @property
    def closed(self) -> bool:
        """True once the server is stopping: open streams should end."""
        return self._closed

    def subscribe(self, run_id: str) -> Subscription:
        """Register the calling coroutine's loop for news about ``run_id``."""
        subscription = Subscription(run_id, asyncio.get_running_loop())
        with self._lock:
            self._subscriptions.setdefault(run_id, set()).add(subscription)
        return subscription

    def unsubscribe(self, subscription: Subscription) -> None:
        with self._lock:
            subscribers = self._subscriptions.get(subscription.run_id)
            if subscribers is None:
                return
            subscribers.discard(subscription)
            if not subscribers:
                del self._subscriptions[subscription.run_id]

    def notify(self, run_id: str) -> None:
        """Wake everyone following ``run_id``. Never blocks the caller."""
        with self._lock:
            subscribers = tuple(self._subscriptions.get(run_id, ()))
        for subscription in subscribers:
            if not subscription.wake():
                self.unsubscribe(subscription)

    def open(self) -> None:
        self._closed = False

    def close(self) -> None:
        """Ask every open stream to end (server shutdown)."""
        self._closed = True
        with self._lock:
            subscribers = [sub for group in self._subscriptions.values() for sub in group]
        for subscription in subscribers:
            subscription.wake()

    def subscriber_count(self, run_id: Optional[str] = None) -> int:
        with self._lock:
            if run_id is not None:
                return len(self._subscriptions.get(run_id, ()))
            return sum(len(group) for group in self._subscriptions.values())
