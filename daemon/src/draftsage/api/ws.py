# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""WebSocket /v1/events (spec 01 4.7, 00-visao-geral secao 4). So push; comandos sao REST."""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
from datetime import UTC, datetime
from typing import Any, Literal

import structlog
from fastapi import APIRouter, WebSocket
from pydantic import BaseModel, ValidationError
from starlette.websockets import WebSocketDisconnect, WebSocketState

from draftsage import API_VERSION
from draftsage.api.deps import Core, token_ok
from draftsage.core.events import AdvisorAnswered, Event, StatePatch, SuggestionUpdated

log = structlog.stdlib.get_logger(__name__)
router = APIRouter()

TOPICS = (
    "state.patch",
    "suggestion.updated",
    "action.executed",
    "action.rejected",
    "advisor.result",
    "config.changed",
    "toast",
    "daemon.health",
    "system.changed",
    "system.activation",
)
QUEUE_MAX = 128
CLOSE_POLICY = 1008
CLOSE_TRY_AGAIN = 1013
CLOSE_INCOMPATIBLE = 4000


class Hello(BaseModel):
    type: Literal["hello"]
    token: str
    client: str = "panel"
    client_version: str = ""
    api_version: str


class Welcome(BaseModel):
    type: Literal["welcome"] = "welcome"
    api_version: str
    rev: int
    seq: Literal[0] = 0
    state: dict[str, Any]


class Envelope(BaseModel):
    v: Literal[1] = 1
    type: str
    seq: int
    rev: int
    ts: str
    data: Any = None


def _ts() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def _major(version: str) -> str:
    return version.split(".", 1)[0]


def event_data(ev: Event) -> Any:
    if isinstance(ev, StatePatch):
        return {"slice": ev.slice, "value": ev.value}
    if isinstance(ev, SuggestionUpdated):
        return ev.suggestions
    if isinstance(ev, AdvisorAnswered):
        return ev.result
    return ev.model_dump(mode="json")


@router.websocket("/v1/events")
async def events(ws: WebSocket) -> None:
    core: Core = ws.app.state.core
    origin = ws.headers.get("origin")
    if origin is not None and not re.match(core.ctx.settings.api.cors_origin_regex, origin):
        # Antes do accept(): o handshake e recusado (HTTP 403).
        await ws.close(code=CLOSE_POLICY)
        return
    await ws.accept()
    try:
        async with asyncio.timeout(core.hello_timeout_s):
            raw = await ws.receive_text()
        hello = Hello.model_validate_json(raw)
    except (TimeoutError, ValidationError, ValueError):
        await ws.close(code=CLOSE_POLICY)
        return
    except WebSocketDisconnect:
        return
    if not token_ok(core, hello.token):
        await ws.close(code=CLOSE_POLICY)
        return
    if _major(hello.api_version) != _major(API_VERSION):
        await ws.close(code=CLOSE_INCOMPATIBLE, reason="incompatible_api")
        return
    # Assina antes do snapshot para nao perder nada entre os dois.
    with core.ctx.bus.subscribe(TOPICS, maxsize=QUEUE_MAX) as sub:
        snap = core.ctx.state.snapshot
        welcome = Welcome(api_version=API_VERSION, rev=snap.rev, state=snap.model_dump(mode="json"))
        await ws.send_text(welcome.model_dump_json())
        core.ws_clients += 1
        log.info(
            "ws.welcome",
            client=hello.client,
            version=hello.client_version,
            origin=origin,
            matchup=(snap.matchup or {}).get("status"),
        )
        try:
            await _pump(core, ws, sub, snap.rev)
        finally:
            core.ws_clients -= 1
            log.info("ws.closed", client=hello.client)
    if ws.client_state == WebSocketState.CONNECTED:
        with contextlib.suppress(Exception):
            await ws.close()


async def _pump(core: Core, ws: WebSocket, sub: Any, start_rev: int) -> None:
    seq = 0
    rev = start_rev
    lock = asyncio.Lock()

    async def send(type_: str, data: Any, ev_rev: int) -> None:
        nonlocal seq, rev
        async with lock:
            seq += 1
            # Coalescencia pode reordenar fatias; rev enviado nunca volta (painel faria resync).
            rev = max(rev, ev_rev)
            env = Envelope(type=type_, seq=seq, rev=rev, ts=_ts(), data=data)
            await ws.send_text(env.model_dump_json())

    async def pusher() -> None:
        while True:
            ev = await sub.get()
            if sub.dropped:
                await ws.close(code=CLOSE_TRY_AGAIN)
                return
            ev_rev = ev.rev if isinstance(ev, StatePatch) else core.ctx.state.rev
            if isinstance(ev, StatePatch) and ev.rev <= start_rev:
                continue  # ja estava no welcome
            await send(ev.topic, event_data(ev), ev_rev)

    async def pinger() -> None:
        while True:
            await asyncio.sleep(core.ws_ping_s)
            await send("ping", None, core.ctx.state.rev)

    async def reader() -> None:
        while True:
            msg = await ws.receive_text()
            with contextlib.suppress(ValueError):
                if json.loads(msg).get("type") == "pong":
                    continue

    tasks = [asyncio.create_task(c()) for c in (pusher, pinger, reader)]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for t in tasks:
            t.cancel()
        results = await asyncio.gather(*tasks, return_exceptions=True)
        for r in results:
            if isinstance(r, Exception) and not isinstance(r, WebSocketDisconnect):
                log.debug("ws.closed", error=type(r).__name__)
