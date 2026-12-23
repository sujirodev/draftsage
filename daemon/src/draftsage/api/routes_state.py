# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends

from draftsage.api.deps import Core, get_core, require_token

router = APIRouter(dependencies=[Depends(require_token)])


@router.get("/v1/state")
async def state(core: Annotated[Core, Depends(get_core)]) -> dict[str, Any]:
    return core.ctx.state.snapshot.model_dump(mode="json")
