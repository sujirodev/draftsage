# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Fonte Lolalytics (endpoint interno, sem API publica; uso pessoal, 1 req/s, cache agressivo).

Verificado em 2026-12-22: `GET https://a1.lolalytics.com/mega/?ep=build-full&v=1&patch=16.24
&c=<slug>&lane=<lane>&tier=<tier>&queue=ranked&region=all` devolve JSON com `header` e
`summary.pick` (runas, feiticos, itens, ordem de skills). O nome `build-full` nao e documentado;
`ep=build` responde "invalid end point". robots.txt permite `/` para `User-agent: *`
(Content-Signal: search=yes, ai-train=no). Termos de uso nao lidos (Q-16).

ARAM (AJ-25, verificado em 2026-12-22, docs/pesquisa/fontes-por-modo.md): o mesmo `build-full`
com `lane=all&queue=aram` responde no formato do Rift (`header.queue` 450, `header.lane` com
uma rota ficticia, ignorada). A Lolalytics nao tem ARAM: Desordem; a build de ARAM serve de
aproximacao.
"""

from __future__ import annotations

import httpx2
from aiolimiter import AsyncLimiter
from pydantic import BaseModel, ConfigDict

from draftsage.builds.models import BuildMode, BuildModel, BuildStats, Items, Position, Runes
from draftsage.builds.provider import NoBuildData, ProviderError, skills_from_digits, unique
from draftsage.builds.static_data import StaticDataLoader

URL = "https://a1.lolalytics.com/mega/"
_LANES: dict[str, str] = {
    "top": "top",
    "jungle": "jungle",
    "middle": "middle",
    "bottom": "bottom",
    "utility": "support",
}


class _M(BaseModel):
    model_config = ConfigDict(extra="ignore")


class _Header(_M):
    lane: str
    n: int
    wr: float
    pr: float | None = None


class _RuneSet(_M):
    pri: list[int]
    sec: list[int]
    mod: list[int]


class _RunesRaw(_M):
    set: _RuneSet


class _Sums(_M):
    ids: list[int]


class _SkillOrder(_M):
    id: int


class _Set(_M):
    set: list[int]


class _Pick(_M):
    id: int


class _ItemsRaw(_M):
    start: _Set
    core: _Set
    item4: list[_Pick] = []
    item5: list[_Pick] = []
    item6: list[_Pick] = []


class _PickSummary(_M):
    skillorder: _SkillOrder
    sums: _Sums
    runes: _RunesRaw
    items: _ItemsRaw


class _Summary(_M):
    pick: _PickSummary


class _BuildFull(_M):
    header: _Header
    summary: _Summary


class LolalyticsProvider:
    name = "lolalytics"
    supports_patch = True

    def __init__(
        self,
        client: httpx2.AsyncClient,
        static: StaticDataLoader,
        limiter: AsyncLimiter | None = None,
        mode: BuildMode = "rift",
    ) -> None:
        self._client = client
        self._static = static
        self._limiter = limiter or AsyncLimiter(1, 1)
        self.mode = mode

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
        aram = self.mode == "aram"
        if not aram and position is None:
            raise NoBuildData("Lolalytics: build de Summoner's Rift sem rota")
        lane = "all" if aram or position is None else _LANES[position]
        params = {
            "ep": "build-full",
            "v": "1",
            "patch": patch,
            "c": champ.slug,
            "lane": lane,
            "tier": tier,
            "queue": "aram" if aram else "ranked",
            "region": "all",
        }
        async with self._limiter:
            try:
                r = await self._client.get(URL, params=params)
                r.raise_for_status()
                payload = r.json()
            except (httpx2.HTTPError, ValueError) as e:
                raise ProviderError(f"Lolalytics: {e}") from e
        b = _BuildFull.model_validate(payload)
        if not aram and b.header.lane != lane:
            raise NoBuildData(f"Lolalytics sem dados em {lane} (veio {b.header.lane})")
        p = b.summary.pick
        perks = p.runes.set.pri + p.runes.set.sec + p.runes.set.mod
        primary, sub = static.rune_styles(perks)
        core = p.items.core.set
        later = [x.id for x in p.items.item4 + p.items.item5 + p.items.item6]
        if not p.skillorder.id:
            raise ProviderError("Lolalytics sem ordem de skills")
        return BuildModel(
            champion_id=champion_id,
            position=None if aram else position,
            mode=self.mode,
            patch=patch,
            tier=tier,
            runes=Runes(primary_style_id=primary, sub_style_id=sub, perk_ids=perks),
            spells=p.sums.ids,
            items=Items(start=p.items.start.set, core=core, situational=unique(later, core)),
            skill_order=skills_from_digits(str(p.skillorder.id)),
            stats=BuildStats(
                games=b.header.n,
                win_rate=b.header.wr / 100,
                pick_rate=None if b.header.pr is None else b.header.pr / 100,
            ),
            source=self.name,
        )
