# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Servico `lcu`: maquina de estados waiting_client -> connecting -> connected (RF-02, RF-05).

A cada conexao: espera o REST responder, abre o WAMP e assina os topicos, ressincroniza por
GET e so entao consome os eventos (o que chegou durante os GETs fica no buffer do socket).
Queda do WAMP ou do REST volta para a descoberta, porque porta e senha mudam por launch.
"""

from __future__ import annotations

import ssl
from typing import Any

import structlog

from draftsage.config.settings import LcuSettings
from draftsage.core import reducers
from draftsage.core.events import LcuApiEvent
from draftsage.core.modes import gameflow_info
from draftsage.core.supervisor import Context
from draftsage.lcu.discovery import ClientInfo, ClientWatch
from draftsage.lcu.http import LcuHttp, LcuUnavailable
from draftsage.lcu.projections import (
    patch_from_version,
    project_champ_select,
    region_from_locale,
)
from draftsage.lcu.session import LcuSession
from draftsage.lcu.wamp import LcuDisconnected, WampClient

log = structlog.stdlib.get_logger(__name__)

URI_PHASE = "/lol-gameflow/v1/gameflow-phase"
URI_GF_SESSION = "/lol-gameflow/v1/session"
URI_READY_CHECK = "/lol-matchmaking/v1/ready-check"
URI_CS_SESSION = "/lol-champ-select/v1/session"
URI_PICKABLE = "/lol-champ-select/v1/pickable-champion-ids"
URI_SUMMONER = "/lol-summoner/v1/current-summoner"
URI_REGION = "/riotclient/region-locale"
URI_VERSION = "/lol-patch/v1/game-version"
# Fase do gameflow -> recurso relido por GET na entrada da fase.
PHASE_FETCH = {"ReadyCheck": URI_READY_CHECK, "ChampSelect": URI_CS_SESSION}


class LcuConnector:
    name = "lcu"

    def __init__(
        self,
        watch: ClientWatch,
        settings: LcuSettings | None = None,
        *,
        ssl_ctx: ssl.SSLContext | None = None,
        ready_timeout_s: float = 5.0,
        ready_poll_s: float = 1.0,
    ) -> None:
        self.watch = watch
        self.settings = settings or LcuSettings()
        self._ssl_ctx = ssl_ctx
        self._ready_timeout = ready_timeout_s
        self._ready_poll = ready_poll_s
        self.http: LcuHttp | None = None
        self.wamp: WampClient | None = None
        self.summoner_id: int | None = None
        self.connections = 0
        self._pickable: int | None = None
        self._cs_raw: Any = None
        self._gameflow: dict[str, Any] | None = None

    async def run(self, ctx: Context) -> None:
        while True:
            await ctx.state.apply(reducers.connection("waiting_client", ctx.clock.now()))
            info = await self.watch.wait_up()
            await ctx.state.apply(reducers.connection("connecting", ctx.clock.now()))
            try:
                await self._connected(ctx, info)
            except (LcuDisconnected, LcuUnavailable) as e:
                log.info("lcu.disconnected", reason=str(e))
            finally:
                await self._cleanup()
            await ctx.clock.sleep(self._ready_poll)

    async def _cleanup(self) -> None:
        wamp, self.wamp = self.wamp, None
        http, self.http = self.http, None
        if wamp is not None:
            await wamp.close()
        if http is not None:
            await http.aclose()
        self.summoner_id = None
        self._pickable = self._cs_raw = self._gameflow = None

    async def _connected(self, ctx: Context, info: ClientInfo) -> None:
        session = LcuSession.from_info(info, self._ssl_ctx)
        http = self.http = LcuHttp(
            session.http_client(),
            clock=ctx.clock,
            min_interval_ms=self.settings.min_request_interval_ms,
        )
        await self._wait_ready(ctx, self.http)
        self.wamp = WampClient(
            session,
            max_size=self.settings.wamp_max_message_bytes,
            keepalive_s=self.settings.wamp_keepalive_s,
        )
        await self.wamp.open()
        region, patch = await self._resync(ctx, self.http)
        self.connections += 1
        await ctx.state.apply(reducers.connection("connected", ctx.clock.now(), region, patch))
        log.info("lcu.connected", port=info.port, region=region, patch=patch)
        async for ev in self.wamp.events():
            prev = ctx.state.snapshot.gameflow.phase
            await self.handle(ctx, ev.uri, ev.event_type, ev.data)
            if ev.uri == URI_PHASE and ev.data != prev and ev.data in PHASE_FETCH:
                await self._fetch(ctx, http, PHASE_FETCH[ev.data])

    async def _fetch(self, ctx: Context, http: LcuHttp, uri: str) -> None:
        """Le o recurso da fase nova por GET e repassa como evento.

        Garante que as features vejam o ready-check / champ select mesmo se o evento WAMP do
        recurso nao chegar (spec 01, CA-02/RF-18); duplicatas sao filtradas pelas features.
        """
        try:
            r = await http.get(uri, retries=0)
        except LcuUnavailable as e:
            log.warning("lcu.phase_fetch_failed", uri=uri, error=str(e))
            return
        log.info("lcu.phase_fetch", uri=uri, status=r.status)
        if r.ok:
            await self.handle(ctx, uri, "Update", r.body)

    async def _wait_ready(self, ctx: Context, http: LcuHttp) -> None:
        """O lockfile aparece antes do REST responder; espera a fase do gameflow.

        Prazo curto de proposito: lockfile velho (porta morta) volta para a descoberta,
        que rele o arquivo; assim a troca de porta reconecta em poucos segundos (CA-12).
        """
        deadline = ctx.clock.monotonic() + self._ready_timeout
        while True:
            try:
                if (await http.get(URI_PHASE, retries=0)).ok:
                    return
            except LcuUnavailable:
                pass
            if ctx.clock.monotonic() >= deadline:
                raise LcuUnavailable("LCU nao respondeu a tempo")
            await ctx.clock.sleep(self._ready_poll)

    async def _resync(self, ctx: Context, http: LcuHttp) -> tuple[str | None, str | None]:
        summoner = await http.get(URI_SUMMONER)
        if summoner.ok and isinstance(summoner.body, dict):
            sid = summoner.body.get("summonerId")
            self.summoner_id = sid if isinstance(sid, int) else None
        region = region_from_locale((await http.get(URI_REGION)).body)
        patch = patch_from_version((await http.get(URI_VERSION)).body)
        for uri in (URI_PHASE, URI_GF_SESSION, URI_READY_CHECK, URI_CS_SESSION, URI_PICKABLE):
            r = await http.get(uri)
            await self.handle(ctx, uri, "Update" if r.ok else "Delete", r.body if r.ok else None)
        return region, patch

    async def handle(self, ctx: Context, uri: str, event_type: str, data: Any) -> None:
        """Aplica um evento (WAMP ou snapshot GET) ao estado e repassa ao bus."""
        deleted = event_type == "Delete"
        if uri == URI_PHASE and isinstance(data, str):
            if data != ctx.state.snapshot.gameflow.phase:
                log.info("lcu.phase", phase=data)
            await ctx.state.apply(reducers.gameflow_phase(data))
            if data != "ChampSelect":
                self._cs_raw = None
        elif uri == URI_GF_SESSION:
            info = gameflow_info(None if deleted else data)
            if info != self._gameflow:
                self._gameflow = info
                if info["mode"] is not None:
                    log.info("lcu.mode", **info)
                await ctx.state.apply(reducers.gameflow_session(info))
                if self._cs_raw is not None:
                    await self._project(ctx)
        elif uri == URI_CS_SESSION:
            self._cs_raw = None if deleted else data
            await self._project(ctx)
        elif uri == URI_PICKABLE:
            self._pickable = None if deleted or not isinstance(data, list) else len(data)
            if self._cs_raw is not None:
                await self._project(ctx)
        await ctx.bus.publish(LcuApiEvent(uri=uri, event_type=event_type, data=data))

    async def _project(self, ctx: Context) -> None:
        value = project_champ_select(
            self._cs_raw,
            received_at=ctx.clock.now(),
            pickable_ids_count=self._pickable,
            gameflow=self._gameflow,
        )
        await ctx.state.apply(reducers.champ_select(value))
