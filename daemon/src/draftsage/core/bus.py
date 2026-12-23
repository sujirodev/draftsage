# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Event bus em processo com filas limitadas por assinante (ADR-08)."""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import AsyncIterator, Iterable

import structlog

from draftsage.core.events import Event

log = structlog.stdlib.get_logger(__name__)

DEFAULT_MAXSIZE = 256
BACKPRESSURE_TIMEOUT_S = 1.0


class _Entry:
    __slots__ = ("event", "key")

    def __init__(self, key: str | None, event: Event) -> None:
        self.key = key
        self.event = event


class Subscription:
    def __init__(self, bus: EventBus, topics: frozenset[str], maxsize: int) -> None:
        self._bus = bus
        self.topics = topics
        self.maxsize = maxsize
        self._items: deque[_Entry] = deque()
        self._pending: dict[str, _Entry] = {}
        self._readable = asyncio.Event()
        self._writable = asyncio.Event()
        self.dropped = 0
        self.coalesced = 0

    def matches(self, topic: str) -> bool:
        return not self.topics or topic in self.topics

    def qsize(self) -> int:
        return len(self._items)

    def _append(self, entry: _Entry) -> None:
        self._items.append(entry)
        if entry.key is not None:
            self._pending[entry.key] = entry
        self._readable.set()

    def offer_state(self, event: Event) -> None:
        key = event.coalesce_key()
        entry = self._pending.get(key)
        if entry is not None:
            entry.event = event
            self.coalesced += 1
            return
        if len(self._items) >= self.maxsize:
            oldest = next((e for e in self._items if e.key is not None), None)
            self.dropped += 1
            if oldest is None:
                return
            self._items.remove(oldest)
            del self._pending[oldest.key]  # type: ignore[arg-type]
        self._append(_Entry(key, event))

    async def put_command(self, event: Event, wait_s: float) -> bool:
        try:
            async with asyncio.timeout(wait_s):
                while len(self._items) >= self.maxsize:
                    self._writable.clear()
                    await self._writable.wait()
        except TimeoutError:
            self.dropped += 1
            log.error("bus.backpressure_timeout", topic=event.topic)
            return False
        self._append(_Entry(None, event))
        return True

    async def get(self) -> Event:
        while not self._items:
            self._readable.clear()
            await self._readable.wait()
        entry = self._items.popleft()
        if entry.key is not None:
            self._pending.pop(entry.key, None)
        self._writable.set()
        return entry.event

    def close(self) -> None:
        self._bus.unsubscribe(self)

    async def __aiter__(self) -> AsyncIterator[Event]:
        while True:
            yield await self.get()

    def __enter__(self) -> Subscription:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


class EventBus:
    def __init__(
        self,
        debounce: dict[str, float] | None = None,
        backpressure_timeout: float = BACKPRESSURE_TIMEOUT_S,
    ) -> None:
        self._subs: list[Subscription] = []
        self._debounce = debounce or {}
        self._backpressure_timeout = backpressure_timeout
        self._debounced: dict[str, Event] = {}
        self._timers: dict[str, asyncio.TimerHandle] = {}

    def subscribe(self, topics: Iterable[str] = (), maxsize: int = DEFAULT_MAXSIZE) -> Subscription:
        """Assina os topicos dados (vazio = todos)."""
        sub = Subscription(self, frozenset(topics), maxsize)
        self._subs.append(sub)
        return sub

    def unsubscribe(self, sub: Subscription) -> None:
        if sub in self._subs:
            self._subs.remove(sub)

    @property
    def dropped(self) -> int:
        return sum(s.dropped for s in self._subs)

    async def publish(self, event: Event) -> None:
        if event.coalesce:
            delay = self._debounce.get(event.topic)
            if delay:
                self._schedule(event, delay)
            else:
                self._deliver_state(event)
            return
        for sub in list(self._subs):
            if sub.matches(event.topic):
                await sub.put_command(event, self._backpressure_timeout)

    def _deliver_state(self, event: Event) -> None:
        for sub in self._subs:
            if sub.matches(event.topic):
                sub.offer_state(event)

    def _schedule(self, event: Event, delay: float) -> None:
        key = event.coalesce_key()
        self._debounced[key] = event
        if key not in self._timers:
            loop = asyncio.get_running_loop()
            self._timers[key] = loop.call_later(delay, self._flush, key)

    def _flush(self, key: str) -> None:
        self._timers.pop(key, None)
        event = self._debounced.pop(key, None)
        if event is not None:
            self._deliver_state(event)

    def close(self) -> None:
        for t in self._timers.values():
            t.cancel()
        self._timers.clear()
        self._debounced.clear()
