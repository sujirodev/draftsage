# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""GET /v1/builds e POST /v1/builds/apply (import manual, sempre disponivel: RF-15).

`mode` (AJ-25): `rift` ou `aram`; sem ele, o modo da champ select atual (fora dela, rift). No
import durante a champ select, `mode` diferente do modo dela responde 409 `unsupported_mode`.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from draftsage.api.deps import Core, get_core, require_token
from draftsage.api.errors import ApiError
from draftsage.builds.models import BuildMode, BuildModel, Position
from draftsage.builds.provider import ProviderUnavailable
from draftsage.core.modes import effective
from draftsage.features.actions import ActionRejectedError

router = APIRouter(dependencies=[Depends(require_token)])

Part = Literal["runes", "spells", "items"]
ALL_PARTS: list[Part] = ["runes", "spells", "items"]


class ApplyRequest(BaseModel):
    champion_id: int = Field(gt=0)
    position: Position | None = None
    parts: list[Part] = Field(default_factory=lambda: list(ALL_PARTS), min_length=1)
    vs: int | None = None
    mode: BuildMode | None = None


class PartResult(BaseModel):
    part: Part
    status: Literal["applied", "rejected"]
    reason: str | None = None
    message: str | None = None


class ApplyResponse(BaseModel):
    results: list[PartResult]


def _mode(core: Core, mode: str | None) -> str:
    if mode is not None:
        return mode
    return effective((core.ctx.state.snapshot.champ_select or {}).get("mode"))


async def _build(
    core: Core, champion_id: int, position: str | None, mode: str, **kw: Any
) -> BuildModel:
    if mode not in ("rift", "aram"):
        raise ApiError(409, "unsupported_mode", f"Sem build importavel no modo {mode}.")
    try:
        return await core.builds.get(
            champion_id, position if mode == "rift" else None, mode=mode, **kw
        )
    except ProviderUnavailable as e:
        raise ApiError(503, "provider_unavailable", "Nenhuma fonte de build respondeu.") from e


@router.get("/v1/builds", response_model=BuildModel)
async def get_build(
    core: Annotated[Core, Depends(get_core)],
    champion_id: Annotated[int, Query(gt=0)],
    position: Position | None = None,
    vs: int | None = None,
    tier: str | None = None,
    mode: BuildMode | None = None,
) -> BuildModel:
    return await _build(core, champion_id, position, _mode(core, mode), vs=vs, tier=tier)


@router.post("/v1/builds/apply", response_model=ApplyResponse)
async def apply_build(
    body: ApplyRequest, core: Annotated[Core, Depends(get_core)]
) -> ApplyResponse:
    if core.ctx.state.snapshot.connection.state != "connected":
        raise ApiError(409, "lcu_disconnected", "Client do League nao conectado.")
    mode = _mode(core, body.mode)
    cs = core.ctx.state.snapshot.champ_select
    if cs is not None and mode != effective(cs.get("mode")):
        # Na champ select so a build do modo dela (revisao do lote 1: Rift na Arena ou no ARAM).
        raise ApiError(409, "unsupported_mode", f"Build de {mode} fora da champ select de {mode}.")
    build = await _build(core, body.champion_id, body.position, mode, vs=body.vs)
    results: list[PartResult] = []
    parts = list(dict.fromkeys(body.parts))
    for part, p in await core.builds.proposals(build, parts, "user"):
        try:
            await core.pipeline.submit(p)
            results.append(PartResult(part=part, status="applied"))
        except ActionRejectedError as e:
            results.append(
                PartResult(part=part, status="rejected", reason=e.code, message=e.message)
            )
    codes = {r.reason for r in results}
    if all(r.status == "rejected" for r in results) and len(codes) == 1:
        code = codes.pop() or "internal"
        if code in ("policy_blocked", "read_only", "lcu_disconnected"):
            status = 403 if code == "policy_blocked" else 409
            raise ApiError(
                status,
                code,
                results[0].message or code,
                {"results": [r.model_dump() for r in results]},
            )
    return ApplyResponse(results=results)
