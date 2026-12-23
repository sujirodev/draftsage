# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""GET/PATCH /v1/plugins e PUT /v1/plugins/{id}: plugins da comunidade no injetor (spec 06)."""

from __future__ import annotations

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from draftsage.api.deps import Core, get_core, require_token
from draftsage.api.errors import ApiError
from draftsage.plugins import PluginError, PluginsStore, Source

router = APIRouter(dependencies=[Depends(require_token)])


class PluginToggle(BaseModel):
    enabled: bool
    ack_risk: bool = False


class PluginsPatch(BaseModel):
    source: Source


def _store(core: Core) -> PluginsStore:
    return PluginsStore(core.ctx.paths, core.ctx.settings)


@router.get("/v1/plugins")
async def list_plugins(core: Annotated[Core, Depends(get_core)]) -> dict[str, Any]:
    return await asyncio.to_thread(_store(core).list)


@router.patch("/v1/plugins")
async def patch_plugins(
    body: PluginsPatch, core: Annotated[Core, Depends(get_core)]
) -> dict[str, Any]:
    store = _store(core)
    await asyncio.to_thread(store.set_source, body.source)
    return await asyncio.to_thread(store.list)


@router.put("/v1/plugins/{plugin_id:path}")
async def set_plugin(
    plugin_id: str, body: PluginToggle, core: Annotated[Core, Depends(get_core)]
) -> dict[str, Any]:
    try:
        return await asyncio.to_thread(
            _store(core).set_enabled, plugin_id, body.enabled, body.ack_risk
        )
    except PluginError as e:
        raise ApiError(e.status, e.code, e.message) from e
