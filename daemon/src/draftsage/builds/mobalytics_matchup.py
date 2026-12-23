# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Mobalytics, matchup (spec 05 5.2.3): `build(filters:{buildId:null, vsChampionSlug})`.

Verificado em 2026-12-22 (`type: "MATCHUP_SPECIFIC"`, `stats {matchCount, wins}`). So o WR do
build inteiro: por item, `win_rate`/`games` ficam nulos. A bota sai de `Core`/`FullBuild` pela
categoria `Boots` do items.json da CommunityDragon.
"""

from __future__ import annotations

import httpx2
from aiolimiter import AsyncLimiter
from pydantic import BaseModel, ConfigDict

from draftsage.builds.matchup_models import (
    Arsenal,
    BootsPick,
    CoreSlot,
    ItemStat,
    MatchupData,
    RuneOption,
    StartPick,
    Stat,
    ratio,
)
from draftsage.builds.mobalytics import _RANKS, _ROLES, URL
from draftsage.builds.models import Position
from draftsage.builds.provider import NoBuildData, ProviderError, unique
from draftsage.builds.static_data import StaticData, StaticDataLoader

QUERY = (
    "query DraftsageMatchup($slug: String!, $role: Rolename, $patch: String, "
    "$rank: LolChampionRankFilter, $vs: String) { lol { champion(filters: {slug: $slug, "
    "role: $role, patch: $patch, rank: $rank, gameMode: SUMMONER_RIFT}) { activeFilters { patch "
    "rank role slug } build(filters: {buildId: null, vsChampionSlug: $vs}) { type role patch "
    "vsChampionSlug perks { IDs style subStyle } items { type items } "
    "stats { matchCount wins } } } } }"
)
CORE_SLOTS = 5


class _M(BaseModel):
    model_config = ConfigDict(extra="ignore")


class _Perks(_M):
    IDs: list[int]
    style: int
    subStyle: int


class _ItemList(_M):
    type: str
    items: list[int] | None = None


class _Stats(_M):
    matchCount: int
    wins: int


class _Build(_M):
    type: str
    vsChampionSlug: str | None = None
    perks: _Perks
    items: list[_ItemList]
    stats: _Stats


class _Active(_M):
    patch: str
    role: str


class _Champion(_M):
    activeFilters: _Active
    build: _Build | None = None


class _Lol(_M):
    champion: _Champion | None = None


class _Data(_M):
    lol: _Lol


class _Response(_M):
    data: _Data | None = None
    errors: list[object] | None = None


def parse_build(
    payload: object,
    static: StaticData,
    *,
    champion_id: int,
    vs_champion_id: int,
    position: Position,
    tier: str,
    patch: str,
) -> MatchupData:
    resp = _Response.model_validate(payload)
    if resp.errors or resp.data is None:
        raise ProviderError(f"Mobalytics GraphQL: {str(resp.errors)[:200]}")
    ch = resp.data.lol.champion
    if ch is None or ch.build is None:
        raise NoBuildData("Mobalytics sem build para o confronto")
    if ch.activeFilters.role != _ROLES[position] or ch.activeFilters.patch != patch:
        raise NoBuildData(f"Mobalytics devolveu {ch.activeFilters.role} {ch.activeFilters.patch}")
    b = ch.build
    if b.type != "MATCHUP_SPECIFIC":
        raise NoBuildData(f"Mobalytics devolveu build {b.type}, nao do confronto")
    games = b.stats.matchCount
    wr = ratio(b.stats.wins, games)
    groups = {g.type: g.items or [] for g in b.items}

    later = unique(groups.get("Core", []) + groups.get("FullBuild", []))
    boot_pos = next((i for i, x in enumerate(later) if x in static.boots), None)
    boots = None
    if boot_pos is not None:
        boots = BootsPick(item_id=later.pop(boot_pos), slot=boot_pos + 1)
    core = [CoreSlot(item_id=x, slot=n) for n, x in enumerate(later[:CORE_SLOTS], 1)]
    taken = set(later[:CORE_SLOTS]) | ({boots.item_id} if boots else set())
    starter = groups.get("Starter", [])
    return MatchupData(
        champion_id=champion_id,
        vs_champion_id=vs_champion_id,
        position=position,
        source="mobalytics",
        patch=patch,
        tier=tier,
        summary=Stat(win_rate=wr, games=games),
        runes_options=[
            RuneOption(
                id="mobalytics:0",
                label="Pagina Mobalytics",
                primary_style_id=b.perks.style,
                sub_style_id=b.perks.subStyle,
                perk_ids=b.perks.IDs,
                win_rate=wr,
                games=games,
                basis="page",
                source="mobalytics",
            )
        ],
        arsenal=Arsenal(
            source="mobalytics",
            start=StartPick(item_ids=starter) if starter else None,
            boots=boots,
            core_order=core,
            situational=[
                ItemStat(item_id=x)
                for x in unique(later[CORE_SLOTS:] + groups.get("Situational", []), list(taken))
            ],
        ),
    )


class MobalyticsMatchupProvider:
    name = "mobalytics"
    breaker_name = "mobalytics_matchup"
    fixed_tier: str | None = None

    def __init__(
        self,
        client: httpx2.AsyncClient,
        static: StaticDataLoader,
        limiter: AsyncLimiter | None = None,
    ) -> None:
        self._client = client
        self._static = static
        self._limiter = limiter or AsyncLimiter(1, 1)  # compartilhado com o MobalyticsProvider

    async def get_matchup(
        self,
        champion_id: int,
        position: Position,
        vs_champion_id: int,
        tier: str,
        patch: str,
    ) -> MatchupData:
        static = await self._static.load(patch)
        variables = {
            "slug": static.champion(champion_id).slug,
            "role": _ROLES[position],
            "patch": patch,
            "rank": _RANKS.get(tier),
            "vs": static.champion(vs_champion_id).slug,
        }
        async with self._limiter:
            try:
                r = await self._client.post(URL, json={"query": QUERY, "variables": variables})
                r.raise_for_status()
                payload = r.json()
            except (httpx2.HTTPError, ValueError) as e:
                raise ProviderError(f"Mobalytics: {e}") from e
        return parse_build(
            payload,
            static,
            champion_id=champion_id,
            vs_champion_id=vs_champion_id,
            position=position,
            tier=tier,
            patch=patch,
        )
