# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""GET /v1/matchup, POST /v1/matchup/pin e POST /v1/matchup/apply (spec 05 4.3, C-28)."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, model_validator

from draftsage.api.deps import Core, get_core, require_token
from draftsage.api.errors import ApiError
from draftsage.api.routes_builds import ApplyResponse, PartResult
from draftsage.builds.matchup_models import MatchupData
from draftsage.builds.models import Position
from draftsage.builds.provider import ProviderUnavailable
from draftsage.features.actions import ActionRejectedError
from draftsage.features.matchup import MatchupError

router = APIRouter(dependencies=[Depends(require_token)])

MatchupPart = Literal["runes", "items"]


class PinRequest(BaseModel):
    champion_id: int | None = Field(default=None, gt=0)
    position: Position | None = None  # ausente = mantem; null = volta para a rota da LCU


class MatchupApplyRequest(BaseModel):
    champion_id: int = Field(gt=0)
    vs: int = Field(gt=0)
    position: Position
    parts: list[MatchupPart] = Field(min_length=1)
    rune_option_id: str | None = None

    @model_validator(mode="after")
    def _check(self) -> MatchupApplyRequest:
        if self.vs == self.champion_id:
            raise ValueError("vs igual a champion_id")
        if "runes" in self.parts and not self.rune_option_id:
            raise ValueError("rune_option_id obrigatorio com runes")
        return self


def _enabled(core: Core) -> None:
    if not core.registry.active("matchup"):
        raise ApiError(409, "feature_disabled", "Funcao matchup desligada.")


async def _data(
    core: Core, champion_id: int, vs: int, position: Position, tier: str | None = None
) -> MatchupData:
    try:
        return await core.matchup.get(champion_id, vs, position, tier)
    except ProviderUnavailable as e:
        raise ApiError(503, "provider_unavailable", "Nenhuma fonte de matchup respondeu.") from e


@router.get("/v1/matchup", response_model=MatchupData)
async def get_matchup(
    core: Annotated[Core, Depends(get_core)],
    champion_id: Annotated[int, Query(gt=0)],
    vs: Annotated[int, Query(gt=0)],
    position: Position,
    tier: str | None = None,
) -> MatchupData:
    _enabled(core)
    if vs == champion_id:
        raise ApiError(422, "validation_error", "vs igual a champion_id.")
    return await _data(core, champion_id, vs, position, tier)


@router.post("/v1/matchup/pin")
async def pin(body: PinRequest, core: Annotated[Core, Depends(get_core)]) -> dict[str, Any]:
    try:
        return await core.matchup.pin(
            body.champion_id, body.position, "position" in body.model_fields_set
        )
    except MatchupError as e:
        raise ApiError(e.status, e.code, e.message) from e


@router.post("/v1/matchup/apply", response_model=ApplyResponse)
async def apply_matchup(
    body: MatchupApplyRequest, core: Annotated[Core, Depends(get_core)]
) -> ApplyResponse:
    _enabled(core)
    if core.ctx.state.snapshot.connection.state != "connected":
        raise ApiError(409, "lcu_disconnected", "Client do League nao conectado.")
    data = await _data(core, body.champion_id, body.vs, body.position)
    try:
        proposals = await core.matchup.proposals(
            data, list(dict.fromkeys(body.parts)), body.rune_option_id
        )
    except MatchupError as e:
        raise ApiError(e.status, e.code, e.message) from e
    results: list[PartResult] = []
    for part, p in proposals:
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
            raise ApiError(
                403 if code == "policy_blocked" else 409,
                code,
                results[0].message or code,
                {"results": [r.model_dump() for r in results]},
            )
    return ApplyResponse(results=results)
