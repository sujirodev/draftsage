# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
from __future__ import annotations

import os
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from draftsage import API_VERSION, __version__
from draftsage.api.deps import Core, get_core

router = APIRouter()


class Health(BaseModel):
    name: str
    version: str
    api_version: str
    pid: int
    lcu: str
    started_at: str
    # Modo replay de dev (AJ-05): LCU = FakeLcu tocando `replay.scenario`.
    mode: Literal["normal", "replay"] = "normal"
    replay: dict[str, Any] | None = None


@router.get("/v1/health", response_model=Health)
async def health(core: Annotated[Core, Depends(get_core)]) -> Health:
    return Health(
        name="draftsage",
        version=__version__,
        api_version=API_VERSION,
        pid=os.getpid(),
        lcu=core.ctx.state.snapshot.connection.state,
        started_at=core.started_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        mode="replay" if core.replay is not None else "normal",
        replay=core.replay.info() if core.replay is not None else None,
    )
