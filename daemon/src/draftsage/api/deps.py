# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Nucleo montado (Core), autenticacao Bearer e acesso ao nucleo pelas rotas."""

from __future__ import annotations

import asyncio
import hmac
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any

from fastapi import Request

from draftsage.api.errors import ApiError
from draftsage.builds.arena import ArenaData
from draftsage.builds.chain import BuildChain
from draftsage.builds.matchup_chain import MatchupChain
from draftsage.builds.static_data import StaticDataLoader
from draftsage.core.supervisor import Context, Service, Supervisor
from draftsage.features.actions import ActionPipeline
from draftsage.features.advisor_feature import AdvisorFeature, ClientFactory
from draftsage.features.arena import ArenaFeature
from draftsage.features.auto_accept import AutoAccept, apply_accept
from draftsage.features.auto_import import AutoImport, Builds
from draftsage.features.base import Ranker
from draftsage.features.client_alerts import ClientAlerts
from draftsage.features.hover_on_click import apply_champion_action
from draftsage.features.invites import InviteAccept, apply_invite_accept
from draftsage.features.item_sets import apply_item_sets
from draftsage.features.matchup import MatchupFeature
from draftsage.features.pick_ban_auto import PickBanAuto
from draftsage.features.pick_ban_suggest import PickBanSuggest
from draftsage.features.registry import Registry
from draftsage.features.runes import apply_runes
from draftsage.features.service import FeatureService
from draftsage.features.spells import apply_spells
from draftsage.features.tasks import TaskSet
from draftsage.lcu.connector import LcuConnector
from draftsage.lcu.gateway import LcuGateway
from draftsage.matchup.lane_priors import LanePriors
from draftsage.storage.db import Database

if TYPE_CHECKING:
    from draftsage.dev.replay import ReplayPlayer


@dataclass
class Core:
    ctx: Context
    token: str
    started_at: datetime
    registry: Registry
    gateway: LcuGateway
    pipeline: ActionPipeline
    builds: Builds
    suggest: PickBanSuggest
    advisor: AdvisorFeature
    supervisor: Supervisor
    alerts: ClientAlerts
    matchup: MatchupFeature
    connector: LcuConnector | None = None
    chain: BuildChain | None = None
    matchup_chain: MatchupChain | None = None
    db: Database | None = None
    port: int = 0
    ws_ping_s: float = 20.0
    hello_timeout_s: float = 5.0
    ws_clients: int = 0
    stopping: asyncio.Event = field(default_factory=asyncio.Event)
    server: Any = None  # uvicorn.Server enquanto a API roda
    replay: ReplayPlayer | None = None  # modo replay de dev (AJ-05)

    def request_stop(self, reason: str = "") -> None:
        self.stopping.set()
        if self.server is not None:
            self.server.should_exit = True
        self.supervisor.stop()


def build_core(
    ctx: Context,
    *,
    token: str,
    connector: LcuConnector | None = None,
    chain: BuildChain | None = None,
    static: StaticDataLoader | None = None,
    db: Database | None = None,
    ranker: Ranker | None = None,
    advisor_client: ClientFactory | None = None,
    extra_services: list[Service] | None = None,
    matchup_chain: MatchupChain | None = None,
    priors: LanePriors | None = None,
    replay: ReplayPlayer | None = None,
    aram_chain: BuildChain | None = None,
    arena: ArenaData | None = None,
) -> Core:
    """Liga registry, gateway, pipeline e features ao contexto. Nao abre nada.

    `ranker` substitui o ranqueador/advisor padrao (testes); `advisor_client` troca o cliente
    da Anthropic (testes). `replay`: player do modo replay (AJ-05), roda como servico.
    `aram_chain` e `arena`: fontes de ARAM e da Arena (AJ-25).
    """
    registry = Registry(ctx, db)
    gateway = LcuGateway(
        ctx,
        (lambda: connector.http) if connector else (lambda: None),
        automation=registry.automation,
        summoner_id=(lambda: connector.summoner_id) if connector else (lambda: None),
    )
    handlers = {
        "hover": apply_champion_action,
        "ban": apply_champion_action,
        "lock": apply_champion_action,
        "accept": apply_accept,
        "invite_accept": apply_invite_accept,
        "runes": apply_runes,
        "spells": apply_spells,
        "item_sets": apply_item_sets,
    }
    pipeline = ActionPipeline(ctx, registry, gateway, handlers, db)  # type: ignore[arg-type]
    builds = Builds(ctx, chain, static, aram_chain)
    tasks = TaskSet()
    advisor = AdvisorFeature(ctx, registry, gateway, db, advisor_client, priors, arena)
    matchup = MatchupFeature(ctx, registry, pipeline, builds, matchup_chain, priors, tasks)
    suggest = PickBanSuggest(
        ctx, registry, gateway, tasks, ranker or advisor, priors, matchup.position_of
    )
    features = FeatureService(
        registry,
        AutoAccept(ctx, registry, pipeline, tasks),
        AutoImport(ctx, registry, pipeline, builds, tasks, matchup.position_of),
        PickBanAuto(ctx, registry, pipeline, gateway, tasks),
        suggest,
        tasks,
        matchup,
        InviteAccept(ctx, registry, pipeline, gateway, tasks),
    )
    alerts = ClientAlerts()
    services: list[Service] = [
        features,
        alerts,
        ArenaFeature(ctx, registry, pipeline, arena, static, tasks),
    ]
    if connector is not None:
        services.insert(0, connector)
    if replay is not None:
        services.append(replay)
    services.extend(extra_services or [])
    return Core(
        ctx=ctx,
        token=token,
        started_at=ctx.clock.now(),
        registry=registry,
        gateway=gateway,
        pipeline=pipeline,
        builds=builds,
        suggest=suggest,
        advisor=advisor,
        supervisor=Supervisor(ctx, services),
        alerts=alerts,
        matchup=matchup,
        connector=connector,
        chain=chain,
        matchup_chain=matchup_chain,
        db=db,
        replay=replay,
    )


def get_core(request: Request) -> Core:
    core: Core = request.app.state.core
    return core


def token_ok(core: Core, token: object) -> bool:
    return isinstance(token, str) and hmac.compare_digest(token.encode(), core.token.encode())


def require_token(request: Request) -> None:
    core = get_core(request)
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token_ok(core, token.strip()):
        raise ApiError(401, "unauthorized", "Token ausente ou invalido.")
