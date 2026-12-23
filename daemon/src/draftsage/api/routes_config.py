# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""GET/PATCH /v1/config: config efetiva sem segredos, merge parcial no config.toml do usuario."""

from __future__ import annotations

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends
from pydantic import ValidationError

from draftsage.api.deps import Core, get_core, require_token
from draftsage.api.errors import ApiError
from draftsage.config.settings import (
    ConfigError,
    Settings,
    _read_toml,
    deep_merge,
    default_config_path,
    read_user_config,
    write_user_config,
)
from draftsage.core.events import ConfigChanged
from draftsage.features.base import AUTOMATIONS

router = APIRouter(dependencies=[Depends(require_token)])


def _flatten(data: dict[str, Any], prefix: str = "") -> list[str]:
    keys: list[str] = []
    for k, v in data.items():
        dotted = f"{prefix}{k}"
        keys.extend(_flatten(v, dotted + ".") if isinstance(v, dict) and v else [dotted])
    return keys


def _apply(core: Core, patch: dict[str, Any]) -> Settings:
    path = core.ctx.paths.config
    user = deep_merge(read_user_config(path), patch)
    user.setdefault("schema_version", Settings().schema_version)
    try:
        new = Settings(**deep_merge(_read_toml(default_config_path()), user))
    except ValidationError as e:
        raise ConfigError(str(e)) from e
    write_user_config(path, user)
    return new


@router.get("/v1/config")
async def get_config(core: Annotated[Core, Depends(get_core)]) -> dict[str, Any]:
    return core.ctx.settings.model_dump(mode="json")


@router.patch("/v1/config")
async def patch_config(
    core: Annotated[Core, Depends(get_core)], patch: Annotated[dict[str, Any], Body()]
) -> dict[str, Any]:
    keys = _flatten(patch)
    features = patch.get("features")
    # Qualquer valor que nao seja False conta: o pydantic converte 1, "true" e "yes" em True.
    if isinstance(features, dict) and any(features.get(f, False) is not False for f in AUTOMATIONS):
        raise ApiError(
            409, "risk_ack_required", "Automacoes so ligam por PUT /v1/features com aceite."
        )
    try:
        new = await asyncio.to_thread(_apply, core, patch)
    except ConfigError as e:
        raise ApiError(422, "validation_error", "Config invalida.", {"error": str(e)}) from e
    # A porta em uso nao muda sem reiniciar.
    core.ctx.settings = new.model_copy(update={"api": core.ctx.settings.api})
    await core.ctx.bus.publish(ConfigChanged(keys=keys))
    if any(k.startswith(("features.", "modes.")) for k in keys):
        await core.registry.publish()
    if any(k.startswith("advisor.") for k in keys):
        await core.advisor.configure()
    return core.ctx.settings.model_dump(mode="json")
