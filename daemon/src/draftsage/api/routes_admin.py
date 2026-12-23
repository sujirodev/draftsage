# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Rotas administrativas: segredos, read_only, token, diagnostico e parada."""

from __future__ import annotations

import asyncio
import os
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field

from draftsage import API_VERSION, __version__
from draftsage.api.bootstrap import write_bridges
from draftsage.api.deps import Core, get_core, require_token
from draftsage.config.secrets import clear_anthropic_key, set_anthropic_key
from draftsage.core.instance import rotate_token

router = APIRouter(dependencies=[Depends(require_token)])


class SecretBody(BaseModel):
    api_key: str = Field(min_length=10)


class ReadOnlyBody(BaseModel):
    enabled: bool


class ShutdownBody(BaseModel):
    reason: str = ""


async def _key_changed(core: Core) -> bool:
    await core.advisor.configure()
    return core.registry.key_status == "configured"


@router.put("/v1/secrets/anthropic")
async def put_secret(body: SecretBody, core: Annotated[Core, Depends(get_core)]) -> dict[str, bool]:
    await asyncio.to_thread(set_anthropic_key, body.api_key)
    return {"stored": await _key_changed(core)}


@router.delete("/v1/secrets/anthropic")
async def delete_secret(core: Annotated[Core, Depends(get_core)]) -> dict[str, bool]:
    await asyncio.to_thread(clear_anthropic_key)
    await _key_changed(core)
    return {"stored": False}


@router.post("/v1/readonly")
async def read_only(
    body: ReadOnlyBody, core: Annotated[Core, Depends(get_core)]
) -> dict[str, bool]:
    await core.registry.set_config("features.read_only", body.enabled)
    return {"read_only": core.ctx.settings.features.read_only}


@router.post("/v1/token/rotate")
async def rotate(core: Annotated[Core, Depends(get_core)]) -> dict[str, bool]:
    core.token = await asyncio.to_thread(rotate_token, core.ctx.paths)
    await asyncio.to_thread(write_bridges, core)
    return {"rotated": True}


@router.get("/v1/diagnostics")
async def diagnostics(core: Annotated[Core, Depends(get_core)]) -> dict[str, Any]:
    connector = core.connector
    http = connector.http if connector else None
    return {
        "version": __version__,
        "api_version": API_VERSION,
        "pid": os.getpid(),
        "started_at": core.started_at.isoformat(),
        "rev": core.ctx.state.rev,
        "read_only": core.ctx.settings.features.read_only,
        "supervisor": {
            name: {"running": s.running, "restarts": s.restarts, "last_error": s.last_error}
            for name, s in core.supervisor.status.items()
        },
        "lcu": {
            "state": core.ctx.state.snapshot.connection.state,
            "connections": connector.connections if connector else 0,
            "requests": http.requests if http else 0,
            "writes": core.gateway.writes,
            "refused": core.gateway.blocked,
        },
        "actions": {"executed": core.pipeline.executed, "rejected": core.pipeline.rejected},
        "alerts": {"active": list(core.alerts.alerts.values()), "toasts": core.alerts.toasts},
        "providers": {
            **(core.chain.health() if core.chain else {}),
            **(core.matchup_chain.health() if core.matchup_chain else {}),
        },
        "bus": {"dropped": core.ctx.bus.dropped},
        "ws_clients": core.ws_clients,
    }


@router.post("/v1/shutdown", status_code=202)
async def shutdown(
    core: Annotated[Core, Depends(get_core)], body: ShutdownBody | None = None
) -> Response:
    # Deixa a resposta sair antes de parar o servidor.
    asyncio.get_running_loop().call_later(0.1, core.request_stop, body.reason if body else "api")
    return Response(status_code=202)
