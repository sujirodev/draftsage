# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Fonte Mobalytics (GraphQL interno, sem API publica; uso pessoal, 1 req/s, cache agressivo).

Verificado em 2026-12-22: `POST https://mobalytics.gg/api/lol/graphql/v1/query` aceita a query
abaixo (consulta propria e minima, nao a persisted query do site). Filtros: `role` em
TOP|JUNGLE|MID|ADC|SUPPORT, `rank` em EmeraldPlus/DiamondPlus/..., `patch` 'MAJOR.MINOR'
(so os dois ultimos patches). robots.txt permite `/` (bloqueia so /api/tft e /api/valorant).
Termos de uso nao lidos (Q-16).
"""

from __future__ import annotations

from typing import Any

import httpx2
from aiolimiter import AsyncLimiter
from pydantic import BaseModel, ConfigDict

from draftsage.builds.models import BuildModel, BuildStats, Items, Position, Runes, Skill
from draftsage.builds.provider import NoBuildData, ProviderError, unique
from draftsage.builds.static_data import StaticDataLoader

URL = "https://mobalytics.gg/api/lol/graphql/v1/query"
QUERY = (
    "query DraftsageBuild($slug: String!, $role: Rolename, $patch: String, "
    "$rank: LolChampionRankFilter) { lol { champion(filters: {slug: $slug, role: $role, "
    "patch: $patch, rank: $rank, gameMode: SUMMONER_RIFT}) { activeFilters { patch rank role "
    "slug } build(filters: {buildId: null}) { type role patch spells skillOrder "
    "perks { IDs style subStyle } items { type items } stats { matchCount wins } } } } }"
)
_ROLES: dict[str, str] = {
    "top": "TOP",
    "jungle": "JUNGLE",
    "middle": "MID",
    "bottom": "ADC",
    "utility": "SUPPORT",
}
_RANKS: dict[str, str] = {
    "all": "All",
    "iron": "Iron",
    "bronze": "Bronze",
    "silver": "Silver",
    "gold": "Gold",
    "platinum": "Platinum",
    "platinum_plus": "PlatinumPlus",
    "emerald": "Emerald",
    "emerald_plus": "EmeraldPlus",
    "diamond": "Diamond",
    "diamond_plus": "DiamondPlus",
    "diamond_2_plus": "Diamond2Plus",
    "master": "Master",
    "master_plus": "MasterPlus",
    "grandmaster": "GrandMaster",
    "challenger": "Challenger",
}
_SKILLS: dict[int, Skill] = {1: "Q", 2: "W", 3: "E", 4: "R"}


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
    spells: list[int]
    skillOrder: list[int]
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
    errors: list[Any] | None = None


class MobalyticsProvider:
    name = "mobalytics"
    supports_patch = True

    def __init__(
        self,
        client: httpx2.AsyncClient,
        static: StaticDataLoader,
        limiter: AsyncLimiter | None = None,
    ) -> None:
        self._client = client
        self._static = static
        self._limiter = limiter or AsyncLimiter(1, 1)

    async def get_build(
        self,
        champion_id: int,
        position: Position | None,
        tier: str,
        patch: str,
        vs_champion_id: int | None = None,
    ) -> BuildModel:
        static = await self._static.load(patch)
        champ = static.champion(champion_id)
        if position is None:
            raise NoBuildData("Mobalytics: build de ARAM nao verificada (AJ-25)")
        role = _ROLES[position]
        variables = {"slug": champ.slug, "role": role, "patch": patch, "rank": _RANKS.get(tier)}
        async with self._limiter:
            try:
                r = await self._client.post(URL, json={"query": QUERY, "variables": variables})
                r.raise_for_status()
                payload = r.json()
            except (httpx2.HTTPError, ValueError) as e:
                raise ProviderError(f"Mobalytics: {e}") from e
        resp = _Response.model_validate(payload)
        if resp.errors or resp.data is None:
            raise ProviderError(f"Mobalytics GraphQL: {str(resp.errors)[:200]}")
        ch = resp.data.lol.champion
        if ch is None or ch.build is None:
            raise NoBuildData(f"Mobalytics sem build para {champ.slug} {role}")
        if ch.activeFilters.role != role or ch.activeFilters.patch != patch:
            raise NoBuildData(
                f"Mobalytics devolveu {ch.activeFilters.role} {ch.activeFilters.patch}"
            )
        b = ch.build
        groups = {g.type: g.items or [] for g in b.items}
        core = groups.get("Core", [])
        later = groups.get("FullBuild", []) + groups.get("Situational", [])
        try:
            skills = [_SKILLS[s] for s in b.skillOrder]
        except KeyError as e:
            raise ProviderError(f"Mobalytics skill invalida: {b.skillOrder}") from e
        games = b.stats.matchCount
        return BuildModel(
            champion_id=champion_id,
            position=position,
            patch=patch,
            tier=tier,
            runes=Runes(
                primary_style_id=b.perks.style, sub_style_id=b.perks.subStyle, perk_ids=b.perks.IDs
            ),
            spells=b.spells,
            items=Items(
                start=groups.get("Starter", []), core=core, situational=unique(later, core)
            ),
            skill_order=skills,
            stats=BuildStats(games=games, win_rate=b.stats.wins / games if games else 0.0),
            source=self.name,
        )
