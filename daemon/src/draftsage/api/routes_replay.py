# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Controle do modo replay de dev (AJ-05): pausar, continuar, pular para t e reiniciar.

Mesmo token Bearer das outras rotas. Fora do modo replay respondem 409 `replay_inactive`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from draftsage.api.deps import Core, get_core, require_token
from draftsage.api.errors import ApiError

if TYPE_CHECKING:
    from draftsage.dev.replay import ReplayPlayer

router = APIRouter(prefix="/v1/dev/replay", dependencies=[Depends(require_token)])


class Seek(BaseModel):
    t_ms: int = Field(ge=0)


def _player(core: Core) -> ReplayPlayer:
    if core.replay is None:
        raise ApiError(409, "replay_inactive", "O daemon nao esta em modo replay.")
    return core.replay


@router.get("")
async def replay_state(core: Annotated[Core, Depends(get_core)]) -> dict[str, Any]:
    return _player(core).info()


@router.post("/pause")
async def pause(core: Annotated[Core, Depends(get_core)]) -> dict[str, Any]:
    return await _player(core).pause()


@router.post("/resume")
async def resume(core: Annotated[Core, Depends(get_core)]) -> dict[str, Any]:
    return await _player(core).resume()


@router.post("/seek")
async def seek(body: Seek, core: Annotated[Core, Depends(get_core)]) -> dict[str, Any]:
    return await _player(core).seek(body.t_ms)


@router.post("/restart")
async def restart(core: Annotated[Core, Depends(get_core)]) -> dict[str, Any]:
    return await _player(core).restart()
