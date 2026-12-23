# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""App FastAPI: TrustedHost, CORS (C-12), rotas /v1 e WS /v1/events."""

from __future__ import annotations

from collections.abc import Sequence

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware

from draftsage import __version__
from draftsage.api import (
    errors,
    routes_actions,
    routes_admin,
    routes_advisor,
    routes_builds,
    routes_config,
    routes_features,
    routes_health,
    routes_invites,
    routes_matchup,
    routes_plugins,
    routes_replay,
    routes_state,
    ws,
)
from draftsage.api.deps import Core


def create_app(core: Core, extra_routers: Sequence[APIRouter] = ()) -> FastAPI:
    """`extra_routers`: rotas de outras etapas (ex.: /v1/system* da etapa 4)."""
    app = FastAPI(
        title="draftsage", version=__version__, docs_url=None, redoc_url=None, openapi_url=None
    )
    app.state.core = core
    for r in (
        routes_health.router,
        routes_state.router,
        routes_config.router,
        routes_features.router,
        routes_invites.router,
        routes_builds.router,
        routes_matchup.router,
        routes_actions.router,
        routes_advisor.router,
        routes_admin.router,
        routes_plugins.router,
        routes_replay.router,
        ws.router,
        *extra_routers,
    ):
        app.include_router(r)
    errors.install(app)
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=core.ctx.settings.api.cors_origin_regex,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
        allow_private_network=True,
    )
    # Por ultimo = mais externo: Host invalido nem chega no CORS.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    return app
