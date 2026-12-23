# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from draftsage.api.deps import Core, get_core, require_token

router = APIRouter(dependencies=[Depends(require_token)])


class FeatureToggle(BaseModel):
    enabled: bool
    ack_risk: bool = False
    ack_text_version: int | None = None


@router.get("/v1/features")
async def list_features(core: Annotated[Core, Depends(get_core)]) -> list[dict[str, Any]]:
    return core.registry.list()


@router.put("/v1/features/{feature_id}")
async def set_feature(
    feature_id: str, body: FeatureToggle, core: Annotated[Core, Depends(get_core)]
) -> dict[str, Any]:
    feature = await core.registry.set(
        feature_id, body.enabled, body.ack_risk, body.ack_text_version
    )
    if feature_id == "advisor":
        await core.advisor.publish_state()
    return feature
