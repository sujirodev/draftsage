# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""POST /v1/actions/hover (so hover, nunca completed) e POST /v1/suggestions/refresh."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from draftsage.api.deps import Core, get_core, require_token
from draftsage.api.errors import ApiError
from draftsage.features.actions import Proposal
from draftsage.lcu.gateway import LcuNotConnected
from draftsage.lcu.http import LcuUnavailable

router = APIRouter(dependencies=[Depends(require_token)])


class HoverRequest(BaseModel):
    champion_id: int = Field(gt=0)
    action_id: int | None = None
    champ_select_id: str | None = None


class HoverResponse(BaseModel):
    status: str
    action_id: int


@router.post("/v1/actions/hover", response_model=HoverResponse)
async def hover(body: HoverRequest, core: Annotated[Core, Depends(get_core)]) -> HoverResponse:
    p = Proposal("hover", "user", body.model_dump())
    result = await core.pipeline.submit(p)
    return HoverResponse(status=result.status, action_id=result.details["action_id"])


@router.post("/v1/suggestions/refresh")
async def refresh_suggestions(core: Annotated[Core, Depends(get_core)]) -> dict[str, Any]:
    if core.ctx.state.snapshot.connection.state != "connected":
        raise ApiError(409, "lcu_disconnected", "Client do League nao conectado.")
    try:
        value = await core.suggest.refresh()
    except (LcuNotConnected, LcuUnavailable) as e:
        raise ApiError(409, "lcu_disconnected", "Client do League nao conectado.") from e
    return {"suggestions": value}
