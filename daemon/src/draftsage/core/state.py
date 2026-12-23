# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Store de estado versionado: snapshot imutavel, rev monotono, state.patch por fatia."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from draftsage.core.bus import EventBus
from draftsage.core.events import StatePatch

SLICES = (
    "connection",
    "gameflow",
    "champ_select",
    "features",
    "builds",
    "suggestions",
    "matchup",
    "advisor",
    "health",
    "auto_accept",
    "invites",
    "replay",
    "arena",
    "mode",
)


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ConnectionSlice(_Frozen):
    state: Literal["waiting_client", "connecting", "connected"] = "waiting_client"
    since: datetime | None = None
    region: str | None = None
    patch: str | None = None


class GameflowSlice(_Frozen):
    phase: str = "None"


class StateSnapshot(_Frozen):
    """Estado de GET /v1/state (spec 01 4.4). Fatias ainda nao tipadas ficam como dict."""

    rev: int = 0
    connection: ConnectionSlice = Field(default_factory=ConnectionSlice)
    gameflow: GameflowSlice = Field(default_factory=GameflowSlice)
    champ_select: dict[str, Any] | None = None
    features: list[dict[str, Any]] = Field(default_factory=list)
    builds: dict[str, Any] = Field(default_factory=lambda: {"current": None, "status": "idle"})
    suggestions: dict[str, Any] | None = None
    matchup: dict[str, Any] = Field(default_factory=lambda: {"status": "idle"})
    advisor: dict[str, Any] = Field(default_factory=dict)
    health: dict[str, Any] = Field(default_factory=dict)
    # Ultima decisao do auto-accept (AJ-10): {episode, outcome, reason, delay_ms, at}.
    auto_accept: dict[str, Any] = Field(default_factory=lambda: {"last": None})
    # Ultima decisao sobre convite de amigo (AJ-26): {invitation_id, from_puuid, from_name,
    # outcome, reason, phase, delay_ms, at}.
    invites: dict[str, Any] = Field(default_factory=lambda: {"last": None})
    # Modo replay de dev (AJ-05): cenario, status, t_ms, velocidade. None fora do replay.
    replay: dict[str, Any] | None = None
    # Arena (AJ-25): parceiros do trio, duplas, augments e itens. None fora da Arena.
    arena: dict[str, Any] | None = None
    # Modo de jogo pela sessao do gameflow (AJ-25, core/modes.py): {mode, queue_id, game_mode,
    # map_id}; `mode` None no lobby e fora de partida (a champ select traz o seu `mode`).
    mode: dict[str, Any] = Field(
        default_factory=lambda: {"mode": None, "queue_id": None, "game_mode": None, "map_id": None}
    )


Reducer = Callable[[StateSnapshot], dict[str, Any]]


class StateStore:
    def __init__(self, bus: EventBus | None = None, initial: StateSnapshot | None = None) -> None:
        self._bus = bus
        self._snap = initial or StateSnapshot()

    @property
    def snapshot(self) -> StateSnapshot:
        return self._snap

    @property
    def rev(self) -> int:
        return self._snap.rev

    async def apply(self, reducer: Reducer) -> list[StatePatch]:
        """Aplica um reducer puro que devolve {fatia: novo valor}; um rev por chamada."""
        return await self._commit(reducer(self._snap))

    async def set_slice(self, name: str, value: Any) -> StatePatch | None:
        patches = await self._commit({name: value})
        return patches[0] if patches else None

    async def _commit(self, changes: dict[str, Any]) -> list[StatePatch]:
        unknown = set(changes) - set(SLICES)
        if unknown:
            raise KeyError(f"fatias desconhecidas: {sorted(unknown)}")
        current = self._snap.model_dump(mode="json")
        new_values = {
            k: v.model_dump(mode="json") if isinstance(v, BaseModel) else v
            for k, v in changes.items()
        }
        changed = [k for k, v in new_values.items() if current[k] != v]
        if not changed:
            return []
        rev = self._snap.rev + 1
        self._snap = StateSnapshot.model_validate(current | new_values | {"rev": rev})
        dumped = self._snap.model_dump(mode="json")
        patches = [StatePatch(slice=k, value=dumped[k], rev=rev) for k in changed]
        if self._bus is not None:
            for p in patches:
                await self._bus.publish(p)
        return patches
