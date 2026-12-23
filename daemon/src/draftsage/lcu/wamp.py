# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""WAMP 1.0 da LCU sobre websockets 17.4 (ADR-04, primario desde o spike V-06).

Opcodes: 5 subscribe, 6 unsubscribe, 8 evento `[8, topico, {data, eventType, uri}]`.
Reconexao nunca e feita aqui: a porta muda a cada launch, quem reconecta e o conector.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import structlog
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import WebSocketException
from websockets.typing import Subprotocol

from draftsage.lcu.session import LcuSession

log = structlog.stdlib.get_logger(__name__)

SUBSCRIBE, UNSUBSCRIBE, EVENT = 5, 6, 8

DEFAULT_TOPICS = (
    "OnJsonApiEvent_lol-gameflow_v1_gameflow-phase",
    "OnJsonApiEvent_lol-matchmaking_v1_ready-check",
    "OnJsonApiEvent_lol-champ-select_v1_session",
    "OnJsonApiEvent_lol-champ-select_v1_pickable-champion-ids",
    "OnJsonApiEvent_lol-lobby_v2_received-invitations",
    "OnJsonApiEvent_lol-perks_v1_pages",
    "OnJsonApiEvent_lol-gameflow_v1_session",  # modo de jogo (AJ-25)
)


def topic_for(uri: str) -> str:
    """`/lol-gameflow/v1/gameflow-phase` -> `OnJsonApiEvent_lol-gameflow_v1_gameflow-phase`."""
    return "OnJsonApiEvent" + uri.replace("/", "_")


class LcuDisconnected(Exception):
    """WAMP fechou ou nao abriu."""


@dataclass(frozen=True)
class WampEvent:
    topic: str
    uri: str
    event_type: str
    data: Any
    size: int


def parse_message(raw: str | bytes) -> WampEvent | None:
    if not raw:
        return None
    try:
        msg = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(msg, list) or len(msg) < 3 or msg[0] != EVENT:
        return None
    payload = msg[2] if isinstance(msg[2], dict) else {}
    return WampEvent(
        topic=str(msg[1]),
        uri=str(payload.get("uri", "")),
        event_type=str(payload.get("eventType", "")),
        data=payload.get("data"),
        size=len(raw),
    )


class LcuEvents(Protocol):
    async def open(self) -> None: ...
    def events(self) -> AsyncIterator[WampEvent]: ...
    async def close(self) -> None: ...


class WampClient:
    def __init__(
        self,
        session: LcuSession,
        topics: Sequence[str] = DEFAULT_TOPICS,
        *,
        max_size: int | None = 8 * 1024 * 1024,
        keepalive_s: float = 20,
        open_timeout: float = 10,
    ) -> None:
        self._session = session
        self.topics = list(topics)
        self._max_size = max_size
        self._keepalive = keepalive_s or None
        self._open_timeout = open_timeout
        self._ws: ClientConnection | None = None
        self.max_event_bytes = 0
        self.received = 0

    async def open(self) -> None:
        try:
            self._ws = await connect(
                self._session.ws_url,
                ssl=self._session.context(),
                subprotocols=[Subprotocol("wamp")],
                additional_headers={"Authorization": self._session.auth_header},
                max_size=self._max_size,
                ping_interval=self._keepalive,
                ping_timeout=self._keepalive,
                open_timeout=self._open_timeout,
                proxy=None,
                compression=None,
            )
            for t in self.topics:
                await self._ws.send(json.dumps([SUBSCRIBE, t]))
        except (OSError, TimeoutError, WebSocketException) as e:
            await self.close()
            raise LcuDisconnected(f"WAMP nao abriu: {type(e).__name__}") from e
        log.info("lcu.wamp_open", topics=len(self.topics))

    async def events(self) -> AsyncIterator[WampEvent]:
        if self._ws is None:
            raise LcuDisconnected("WAMP fechado")
        try:
            async for raw in self._ws:
                ev = parse_message(raw)
                if ev is None:
                    continue
                self.received += 1
                self.max_event_bytes = max(self.max_event_bytes, ev.size)
                yield ev
        except (OSError, WebSocketException) as e:
            raise LcuDisconnected(f"WAMP caiu: {type(e).__name__}") from e
        raise LcuDisconnected("WAMP fechado pelo client")

    async def close(self) -> None:
        ws, self._ws = self._ws, None
        if ws is not None:
            await ws.close()

    async def __aenter__(self) -> WampClient:
        await self.open()
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.close()
