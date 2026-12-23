# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Eventos internos do bus: modelos Pydantic congelados."""

from __future__ import annotations

from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict


class Event(BaseModel):
    model_config = ConfigDict(frozen=True)

    topic: ClassVar[str]
    # True = topico de estado: coalescencia "ultimo vence" e descarte do mais antigo.
    # False = comando/auditoria: nunca descartado, backpressure no publicador.
    coalesce: ClassVar[bool] = False

    def coalesce_key(self) -> str:
        return self.topic


class StatePatch(Event):
    topic: ClassVar[str] = "state.patch"
    coalesce: ClassVar[bool] = True

    slice: str
    value: Any
    rev: int

    def coalesce_key(self) -> str:
        return f"{self.topic}:{self.slice}"


class ConfigChanged(Event):
    topic: ClassVar[str] = "config.changed"

    keys: list[str]


class ShutdownRequested(Event):
    topic: ClassVar[str] = "daemon.shutdown"

    reason: str = ""


class LcuApiEvent(Event):
    """Evento WAMP da LCU (opcode 8) para as features. Payload cru so dentro do processo.

    Nao coalesce: as features reagem a transicoes (ready-check pendente -> aceito), e o
    "ultimo vence" apagaria estados intermediarios se o consumidor atrasar.
    """

    topic: ClassVar[str] = "lcu.event"

    uri: str
    event_type: str
    data: Any = None


class ActionExecuted(Event):
    topic: ClassVar[str] = "action.executed"

    proposal_id: str
    kind: str
    origin: str
    details: dict[str, Any] = {}


class ActionRejected(Event):
    topic: ClassVar[str] = "action.rejected"

    proposal_id: str
    kind: str
    reason_code: str
    message: str
    origin: str = ""


class SuggestionUpdated(Event):
    topic: ClassVar[str] = "suggestion.updated"
    coalesce: ClassVar[bool] = True

    suggestions: dict[str, Any] | None = None


class Toast(Event):
    topic: ClassVar[str] = "toast"

    level: str = "info"
    message: str


class AdvisorAnswered(Event):
    """Resposta de POST /v1/advisor/ask, repassada ao painel como `advisor.result`."""

    topic: ClassVar[str] = "advisor.result"

    result: dict[str, Any]
