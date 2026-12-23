# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Amigos para o aceite automatico de convites (AJ-26): lista da LCU e marcacao por puuid."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from draftsage.api.deps import Core, get_core, require_token
from draftsage.api.errors import ApiError
from draftsage.config.settings import ConfigError
from draftsage.features.invites import FRIENDS_URI, friend_name
from draftsage.lcu.gateway import LcuNotConnected
from draftsage.lcu.http import LcuUnavailable

router = APIRouter(dependencies=[Depends(require_token)])
FRIENDS_KEY = "features.auto_accept_invites_opts.friends"


class FriendMark(BaseModel):
    auto_accept: bool


@router.get("/v1/invites/friends")
async def list_friends(core: Annotated[Core, Depends(get_core)]) -> list[dict[str, Any]]:
    """Amigos de `/lol-chat/v1/friends` (nome e status) com a marcacao atual.

    Marcados que nao vieram da LCU (amigo removido) aparecem sem nome, para poder desmarcar.
    """
    marked = core.ctx.settings.features.auto_accept_invites_opts.friends
    try:
        r = await core.gateway.get(FRIENDS_URI)
    except (LcuNotConnected, LcuUnavailable) as e:
        raise ApiError(409, "lcu_disconnected", "Client do League nao conectado.") from e
    raw = r.body if r.ok and isinstance(r.body, list) else []
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for f in raw:
        if not isinstance(f, dict) or not f.get("puuid") or f["puuid"] in seen:
            continue
        seen.add(f["puuid"])
        out.append(
            {
                "puuid": f["puuid"],
                "name": friend_name(f),
                "availability": f.get("availability") or "",
                "auto_accept": f["puuid"] in marked,
            }
        )
    out.sort(key=lambda x: (not x["auto_accept"], x["name"].lower()))
    for puuid in marked:
        if puuid not in seen:
            out.append({"puuid": puuid, "name": "", "availability": "", "auto_accept": True})
    return out


@router.put("/v1/invites/friends/{puuid}")
async def mark_friend(
    puuid: str, body: FriendMark, core: Annotated[Core, Depends(get_core)]
) -> dict[str, Any]:
    if not 0 < len(puuid) <= 128:
        raise ApiError(422, "validation_error", "puuid invalido.")
    friends = list(core.ctx.settings.features.auto_accept_invites_opts.friends)
    if body.auto_accept and puuid not in friends:
        friends.append(puuid)
    elif not body.auto_accept:
        friends = [p for p in friends if p != puuid]
    try:
        await core.registry.set_config(FRIENDS_KEY, friends)
    except ConfigError as e:
        raise ApiError(422, "validation_error", "Config invalida.", {"error": str(e)}) from e
    return {"puuid": puuid, "auto_accept": body.auto_accept, "friends": friends}
