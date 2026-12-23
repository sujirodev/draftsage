# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Daemon inteiro em processo (conector + features + API em uvicorn real) contra o FakeLcu."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx2

from draftsage.api.app import create_app
from draftsage.api.bootstrap import bind_socket, run_daemon
from draftsage.api.deps import Core, build_core
from draftsage.builds.arena import ArenaData
from draftsage.builds.cache import BuildCache
from draftsage.builds.chain import BuildChain
from draftsage.builds.matchup_chain import MatchupChain
from draftsage.builds.models import BuildModel, BuildStats, Items, Position, Runes
from draftsage.builds.static_data import StaticDataLoader
from draftsage.features.advisor_feature import ClientFactory
from draftsage.features.base import Ranker
from draftsage.lcu.connector import LcuConnector
from draftsage.lcu.discovery import ProcInfo
from draftsage.lcu.wamp import topic_for
from draftsage.matchup.lane_priors import LanePriors
from draftsage.storage.db import Database
from tests.fake_lcu.app import FakeLcu
from tests.integration.conftest import fake_discovery, make_ctx

TOKEN = "token-de-teste-0123456789"
SUMMONER_ID = 123
PHASE = "/lol-gameflow/v1/gameflow-phase"
SESSION = "/lol-champ-select/v1/session"
READY_CHECK = "/lol-matchmaking/v1/ready-check"
PICKABLE = "/lol-champ-select/v1/pickable-champion-ids"
BANNABLE = "/lol-champ-select/v1/bannable-champion-ids"
ITEM_SETS = f"/lol-item-sets/v1/item-sets/{SUMMONER_ID}/sets"
USER_SETS = [
    {"uid": "user-a", "title": "Set do usuario A", "blocks": []},
    {"uid": "user-b", "title": "Set do usuario B", "blocks": []},
]


def seed(fake: FakeLcu, region: str = "BR") -> None:
    fake.set(PHASE, "None")
    fake.set("/lol-summoner/v1/current-summoner", {"summonerId": SUMMONER_ID, "puuid": "p"})
    fake.set("/riotclient/region-locale", {"region": region, "locale": "pt_BR"})
    fake.set("/lol-patch/v1/game-version", "16.24.8469498+branch.releases-16-24")
    fake.set(PICKABLE, [1, 103, 157, 238])
    fake.set(BANNABLE, [1, 103, 157, 238, 555])
    fake.set(ITEM_SETS, {"accountId": 1, "itemSets": list(USER_SETS), "timestamp": 1})
    fake.set("/lol-perks/v1/pages", [{"id": 1, "name": "Pagina do usuario", "isEditable": True}])
    fake.set("/lol-perks/v1/inventory", {"canAddCustomPage": True, "ownedPageCount": 2})
    fake.write_responses[("POST", "/lol-perks/v1/pages")] = (200, {"id": 900})


def session(
    *,
    action_type: str = "pick",
    champion: int = 0,
    completed: bool = False,
    in_progress: bool = True,
    cs_id: str = "cs-1",
    left_ms: int = 30000,
) -> dict[str, Any]:
    return {
        "id": cs_id,
        "queueId": 420,
        "isCustomGame": False,
        "localPlayerCellId": 0,
        "myTeam": [
            {"cellId": 0, "championId": champion if completed else 0, "assignedPosition": "middle"}
        ],
        "theirTeam": [{"cellId": 5, "championId": 0}],
        "actions": [
            [
                {
                    "id": 7,
                    "actorCellId": 0,
                    "type": action_type,
                    "championId": champion,
                    "completed": completed,
                    "isInProgress": in_progress,
                }
            ]
        ],
        "bans": {"myTeamBans": [], "theirTeamBans": []},
        "timer": {"phase": "BAN_PICK", "adjustedTimeLeftInPhase": left_ms},
    }


def make_build(champion_id: int, position: Position | None = "middle") -> BuildModel:
    """`position=None`: build de ARAM (cadeia de ARAM do harness, AJ-25)."""
    return BuildModel(
        champion_id=champion_id,
        position=position,
        mode="aram" if position is None else "rift",
        patch="16.24",
        tier="emerald_plus",
        runes=Runes(
            primary_style_id=8100,
            sub_style_id=8300,
            perk_ids=[8112, 8139, 8138, 8135, 8345, 8347, 5008, 5008, 5001],
        ),
        spells=[14, 4],
        items=Items(start=[1056, 2003], core=[6655, 3020], situational=[3157]),
        skill_order=["Q", "W", "E"],
        stats=BuildStats(games=4210, win_rate=0.531),
        source="opgg_mcp",
    )


class StaticProvider:
    name = "opgg_mcp"
    supports_patch = False

    def __init__(self) -> None:
        self.calls = 0

    async def get_build(
        self,
        champion_id: int,
        position: Position | None,
        tier: str,
        patch: str,
        vs_champion_id: int | None = None,
    ) -> BuildModel:
        self.calls += 1
        return make_build(champion_id, position)


@dataclass
class Running:
    core: Core
    api: httpx2.AsyncClient
    fake: FakeLcu
    league: Path

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.core.port}"

    def writes(self) -> list[dict[str, Any]]:
        return list(self.fake.writes)


async def until(pred: Callable[[], bool], within: float = 5.0) -> None:
    async with asyncio.timeout(within):
        while not pred():  # noqa: ASYNC110 - polling de teste
            await asyncio.sleep(0.01)


@asynccontextmanager
async def running_daemon(
    tmp_path: Path,
    fake: FakeLcu,
    *,
    features: dict[str, Any] | None = None,
    connect: bool = True,
    ranker: Ranker | None = None,
    advisor_client: ClientFactory | None = None,
    matchup_chain: Callable[[Any], MatchupChain] | None = None,
    priors: Callable[[Any], LanePriors] | None = None,
    static: StaticDataLoader | None = None,
    arena: Callable[[Any], ArenaData] | None = None,
) -> AsyncIterator[Running]:
    """`matchup_chain`/`priors`/`arena`: fabricas que recebem o Context (relogio e settings)."""
    league = tmp_path / "lol"
    if connect:
        fake.write_lockfile(league)
    ctx = make_ctx(tmp_path)
    if features:
        ctx.settings = ctx.settings.model_copy(
            update={"features": ctx.settings.features.model_copy(update=features)}
        )
    procs = [ProcInfo(4242, "LeagueClientUx.exe", str(league / "LeagueClientUx.exe"))]
    connector = LcuConnector(
        fake_discovery(league, procs if connect else []), ready_timeout_s=1, ready_poll_s=0.05
    )
    db = Database(tmp_path / "state.db")
    await db.open()
    chain = BuildChain(
        [StaticProvider()], BuildCache(None, ctx.clock, 12), ctx.clock, min_games=0, timeout_s=5
    )
    aram_chain = BuildChain(
        [StaticProvider()],
        BuildCache(None, ctx.clock, 12),
        ctx.clock,
        min_games=0,
        timeout_s=5,
        mode="aram",
    )
    core = build_core(
        ctx,
        token=TOKEN,
        connector=connector,
        chain=chain,
        db=db,
        ranker=ranker,
        advisor_client=advisor_client,
        matchup_chain=matchup_chain(ctx) if matchup_chain else None,
        priors=priors(ctx) if priors else None,
        static=static,
        aram_chain=aram_chain,
        arena=arena(ctx) if arena else None,
    )
    core.hello_timeout_s = 0.5
    await core.registry.load()
    sock = bind_socket(0, 1)
    task = asyncio.create_task(run_daemon(core, create_app(core), sock))
    api = httpx2.AsyncClient(
        base_url=f"http://127.0.0.1:{sock.getsockname()[1]}",
        headers={"Authorization": f"Bearer {TOKEN}"},
        trust_env=False,
    )
    try:
        # bridge.json sai logo depois de `started` (run_daemon); esperar os dois evita corrida.
        await until(lambda: core.server is not None and core.server.started)
        await until(ctx.paths.bridge.exists)
        if connect:
            await until(lambda: ctx.state.snapshot.connection.state == "connected")
            await fake.wait_subscribed(topic_for(SESSION))
        yield Running(core, api, fake, league)
    finally:
        core.request_stop()
        await asyncio.wait_for(task, 10)
        await api.aclose()
        sock.close()
