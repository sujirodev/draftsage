# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""FakeLcu: app ASGI com REST dos endpoints usados + WAMP no `/`, servido por uvicorn real.

O daemon usa websockets como cliente WAMP, que precisa de socket de verdade; por isso o fake
sobe num uvicorn em 127.0.0.1 com porta efemera (protocolo `http` no lockfile).

Ferramenta de dev: usada pelos testes (`tests/fake_lcu`) e pelo modo replay
(`draftsage run --replay`, AJ-05). Nunca fala com a LCU real.
"""

from __future__ import annotations

import asyncio
import base64
import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocket, WebSocketDisconnect

from draftsage.lcu.wamp import EVENT, SUBSCRIBE, UNSUBSCRIBE, topic_for

ALL = "OnJsonApiEvent"


def _not_found(uri: str) -> dict[str, Any]:
    return {"errorCode": "RPC_ERROR", "httpStatus": 404, "message": f"fake: {uri}"}


class FakeLcu:
    def __init__(self, password: str = "fake-lcu-senha-0001") -> None:  # noqa: S107
        self.password = password
        self.rest: dict[str, tuple[int, Any]] = {}
        self.writes: list[dict[str, Any]] = []
        # Respostas de escrita por (metodo, uri); sem entrada: PUT grava o corpo no GET (201),
        # o resto responde 204.
        self.write_responses: dict[tuple[str, str], tuple[int, Any]] = {}
        self.gets: list[str] = []
        # Chamado a cada escrita recebida (modo replay grava o log em arquivo).
        self.on_write: Callable[[dict[str, Any]], None] | None = None
        self.subs: dict[WebSocket, set[str]] = {}
        self.port = 0
        self._changed = asyncio.Condition()
        self.app = Starlette(
            routes=[
                WebSocketRoute("/", self._ws),
                Route(
                    "/{path:path}",
                    self._http,
                    methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
                ),
            ]
        )

    # Estado REST -------------------------------------------------------------------------

    def set(self, uri: str, body: Any, status: int = 200) -> None:
        self.rest[uri] = (status, body)

    def delete(self, uri: str) -> None:
        self.rest.pop(uri, None)

    def _authorized(self, header: str | None) -> bool:
        expected = "Basic " + base64.b64encode(f"riot:{self.password}".encode()).decode()
        return header == expected

    async def _http(self, request: Request) -> Response:
        if not self._authorized(request.headers.get("authorization")):
            return JSONResponse({"message": "unauthorized"}, status_code=401)
        uri = "/" + request.path_params["path"]
        if request.method != "GET":
            raw = await request.body()
            body = json.loads(raw) if raw else None
            write = {"method": request.method, "uri": uri, "body": body}
            self.writes.append(write)
            if self.on_write is not None:
                self.on_write(write)
            fixed = self.write_responses.get((request.method, uri))
            if fixed is not None:
                return JSONResponse(fixed[1], status_code=fixed[0])
            if request.method == "PUT":
                self.set(uri, body)
                return Response(status_code=201)
            return Response(status_code=204)
        self.gets.append(uri)
        status, body = self.rest.get(uri, (404, _not_found(uri)))
        return JSONResponse(body, status_code=status)

    # WAMP --------------------------------------------------------------------------------

    async def _ws(self, ws: WebSocket) -> None:
        if not self._authorized(ws.headers.get("authorization")):
            await ws.close(code=1008)
            return
        await ws.accept(subprotocol="wamp")
        self.subs[ws] = set()
        try:
            while True:
                msg = json.loads(await ws.receive_text())
                async with self._changed:
                    if msg[0] == SUBSCRIBE:
                        self.subs[ws].add(msg[1])
                    elif msg[0] == UNSUBSCRIBE:
                        self.subs[ws].discard(msg[1])
                    self._changed.notify_all()
        except WebSocketDisconnect:
            pass
        finally:
            self.subs.pop(ws, None)

    async def wait_subscribed(self, topic: str, within: float = 5.0) -> None:
        async with asyncio.timeout(within), self._changed:
            await self._changed.wait_for(lambda: any(topic in s for s in self.subs.values()))

    async def emit(self, uri: str, event_type: str, data: Any) -> None:
        """Atualiza o REST e manda `[8, topico, {...}]` para quem assinou."""
        if event_type == "Delete":
            self.delete(uri)
        else:
            self.set(uri, data)
        topic = topic_for(uri)
        payload = {"data": data, "eventType": event_type, "uri": uri}
        for ws, topics in list(self.subs.items()):
            if topic in topics or ALL in topics:
                name = topic if topic in topics else ALL
                await ws.send_text(json.dumps([EVENT, name, payload]))

    async def drop_clients(self) -> None:
        for ws in list(self.subs):
            await ws.close(code=1011)
        self.subs.clear()

    # Arquivos ----------------------------------------------------------------------------

    def write_lockfile(self, league_dir: Path) -> Path:
        league_dir.mkdir(parents=True, exist_ok=True)
        p = league_dir / "lockfile"
        p.write_text(f"LeagueClient:4242:{self.port}:{self.password}:http", encoding="utf-8")
        return p


@asynccontextmanager
async def serve(fake: FakeLcu, port: int = 0) -> AsyncIterator[FakeLcu]:
    config = uvicorn.Config(
        fake.app,
        host="127.0.0.1",
        port=port,
        ws="websockets-sansio",
        lifespan="off",
        log_level="warning",
    )
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve())
    try:
        async with asyncio.timeout(5):
            while not server.started:  # noqa: ASYNC110 - uvicorn nao expoe evento
                await asyncio.sleep(0.01)
        fake.port = server.servers[0].sockets[0].getsockname()[1]
        yield fake
    finally:
        server.should_exit = True
        await fake.drop_clients()
        await task
