# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""LcuGateway: unico caminho de escrita na LCU, sempre pelo PolicyGuard (RF-06)."""

from __future__ import annotations

from collections.abc import Callable, Collection
from typing import Any

import structlog

from draftsage.core.supervisor import Context
from draftsage.lcu.http import LcuHttp, LcuResponse
from draftsage.lcu.policy import (
    ITEM_SETS_PATH,
    RUNE_PAGE_PATH,
    PolicyGuard,
    check_item_sets_merge,
    check_rune_page_owned,
)

log = structlog.stdlib.get_logger(__name__)


class LcuNotConnected(Exception):
    """Sem client conectado (API: 409 lcu_disconnected)."""


class LcuWriteFailed(Exception):
    def __init__(self, method: str, path: str, resp: LcuResponse) -> None:
        msg = resp.body.get("message") if isinstance(resp.body, dict) else resp.body
        super().__init__(f"{method} {path}: HTTP {resp.status} {msg or ''}".strip())
        self.status = resp.status
        self.body = resp.body


class LcuGateway:
    def __init__(
        self,
        ctx: Context,
        http: Callable[[], LcuHttp | None],
        *,
        automation: Callable[[], Collection[str]] = frozenset,
        summoner_id: Callable[[], int | None] = lambda: None,
        guard: PolicyGuard | None = None,
    ) -> None:
        self._ctx = ctx
        self._http = http
        self._automation = automation
        self._summoner_id = summoner_id
        self.guard = guard or PolicyGuard()
        self.writes = 0
        self.blocked = 0

    @property
    def summoner_id(self) -> int | None:
        return self._summoner_id()

    def _client(self) -> LcuHttp:
        http = self._http()
        if http is None or self._ctx.state.snapshot.connection.state != "connected":
            raise LcuNotConnected("client do League nao conectado")
        return http

    async def get(self, path: str) -> LcuResponse:
        return await self._client().get(path)

    async def write(self, method: str, path: str, body: Any = None, *, kind: str) -> LcuResponse:
        """Escrita unica (sem retry). Levanta PolicyBlocked, LcuNotConnected ou LcuWriteFailed."""
        try:
            self.guard.check(
                method,
                path,
                body,
                kind=kind,
                phase=self._ctx.state.snapshot.gameflow.phase,
                read_only=self._ctx.settings.features.read_only,
                automation=self._automation(),
            )
            http = self._client()
            if ITEM_SETS_PATH.fullmatch(path):
                current = await http.get(path)
                check_item_sets_merge(current.body if current.ok else None, body)
            elif (page := RUNE_PAGE_PATH.fullmatch(path)) is not None:
                pages = await http.get("/lol-perks/v1/pages")
                check_rune_page_owned(pages.body if pages.ok else None, int(page.group(1)))
        except Exception:
            self.blocked += 1
            raise
        resp = await http.request(method, path, body)
        self.writes += 1
        log.info("lcu.write", method=method, path=path, kind=kind, status=resp.status)
        if not resp.ok:
            raise LcuWriteFailed(method, path, resp)
        return resp
