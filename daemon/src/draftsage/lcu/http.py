# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""REST da LCU: Basic, intervalo minimo entre requests (RNF-11), retry so em GET (RNF-10)."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import Any

import httpx2
import structlog

from draftsage.core.clock import Clock, RealClock

log = structlog.stdlib.get_logger(__name__)

RETRY_STATUS = frozenset({502, 503, 504})


class LcuUnavailable(Exception):
    """Falha de transporte com a LCU (client fechando, porta errada, TLS)."""


@dataclass(frozen=True)
class LcuResponse:
    status: int
    body: Any

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300


class LcuHttp:
    def __init__(
        self,
        client: httpx2.AsyncClient,
        *,
        clock: Clock | None = None,
        min_interval_ms: int = 50,
        get_retries: int = 2,
        retry_delay_s: float = 0.25,
    ) -> None:
        self._client = client
        self._clock = clock or RealClock()
        self._min_interval = min_interval_ms / 1000
        self._get_retries = get_retries
        self._retry_delay = retry_delay_s
        self._lock = asyncio.Lock()
        self._last: float | None = None
        self.requests = 0

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _throttle(self) -> None:
        async with self._lock:
            now = self._clock.monotonic()
            if self._last is not None:
                wait = self._last + self._min_interval - now
                if wait > 0:
                    await self._clock.sleep(wait)
            self._last = self._clock.monotonic()

    async def _send(self, method: str, path: str, body: Any) -> LcuResponse:
        await self._throttle()
        self.requests += 1
        try:
            r = await self._client.request(method, path, json=body)
        except httpx2.TransportError as e:
            raise LcuUnavailable(f"{method} {path}: {type(e).__name__}") from e
        raw = r.content
        try:
            parsed = json.loads(raw) if raw else None
        except ValueError:
            parsed = raw.decode("utf-8", "replace")
        return LcuResponse(r.status_code, parsed)

    async def request(
        self, method: str, path: str, json_body: Any = None, *, retries: int | None = None
    ) -> LcuResponse:
        method = method.upper()
        max_retries = self._get_retries if retries is None else retries
        if method != "GET":
            # Escrita: uma tentativa so. Quem chama e o LcuGateway (PolicyGuard).
            return await self._send(method, path, json_body)
        attempt = 0
        while True:
            try:
                resp = await self._send("GET", path, None)
            except LcuUnavailable:
                if attempt >= max_retries:
                    raise
            else:
                if resp.status not in RETRY_STATUS or attempt >= max_retries:
                    return resp
            attempt += 1
            log.debug("lcu.get_retry", path=path, attempt=attempt)
            await self._clock.sleep(self._retry_delay * attempt)

    async def get(self, path: str, *, retries: int | None = None) -> LcuResponse:
        return await self.request("GET", path, retries=retries)
