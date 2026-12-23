# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""OP.GG MCP, matchup (spec 05 5.2.2): tool `lol_get_lane_matchup_guide`, resposta em JSON.

Verificado em 2026-12-22. Nao usa `data.summary` (e do meu campeao em geral), `single_runes`
nem `summoner_spells` (amostras de 8 a 39 jogos). Sem patch e sem tier: sempre o patch atual
da OP.GG. `single_items[].depth` = n-esimo item comprado: bate com o 1o trio de `core_items`
na fixture (V-M4, teste do adaptador).
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict

from draftsage import __version__
from draftsage.builds.matchup_models import (
    Arsenal,
    BootsPick,
    CoreSlot,
    ItemSetStat,
    ItemStat,
    MatchupData,
    RuneOption,
    StartPick,
    Stat,
    ratio,
)
from draftsage.builds.matchup_provider import pick_order
from draftsage.builds.models import Position
from draftsage.builds.opgg_mcp import _POSITIONS, ToolCaller, mcp_tool_caller, parse_compact
from draftsage.builds.provider import NoBuildData, ProviderError
from draftsage.builds.static_data import StaticDataLoader

TOOL = "lol_get_lane_matchup_guide"
CORE_SLOTS = 5


class _M(BaseModel):
    model_config = ConfigDict(extra="ignore")


class _Count(_M):
    play: int
    win: int


class _Ids(_Count):
    ids: list[int]
    pick_rate: float | None = None


class _PageBuild(_Count):
    primary_page_id: int
    primary_rune_ids: list[int]
    secondary_page_id: int
    secondary_rune_ids: list[int]
    stat_mod_ids: list[int]


class _RunePage(_Count):
    builds: list[_PageBuild] = []


class _Depth(_M):
    depth: int
    items: list[_Ids]


class _Data(_M):
    rune_pages: list[_RunePage] = []
    starter_items: list[_Ids] = []
    boots: list[_Ids] = []
    core_items: list[_Ids] = []
    last_items: list[_Ids] = []
    single_items: list[_Depth] = []


class _Guide(_M):
    position: str
    data: _Data


def _stat(x: _Count) -> dict[str, Any]:
    return {"win_rate": ratio(x.win, x.play), "games": x.play}


def parse_guide(
    raw: Any,
    *,
    champion_id: int,
    vs_champion_id: int,
    position: Position,
    patch: str,
    tier: str = "all",
) -> MatchupData:
    g = _Guide.model_validate(raw)
    if g.position.lower() != _POSITIONS[position]:
        raise NoBuildData(f"OP.GG devolveu posicao {g.position}")
    d = g.data
    if not d.rune_pages:
        raise NoBuildData("OP.GG sem paginas de runas para o confronto")

    options: list[RuneOption] = []
    builds = [b for page in d.rune_pages for b in page.builds]
    for i, b in enumerate(builds):
        perks = b.primary_rune_ids + b.secondary_rune_ids + b.stat_mod_ids
        if len(perks) != 9 or b.primary_page_id == b.secondary_page_id:
            continue
        options.append(
            RuneOption(
                id=f"opgg_mcp:{i}",
                label="Pagina OP.GG",
                primary_style_id=b.primary_page_id,
                sub_style_id=b.secondary_page_id,
                perk_ids=perks,
                basis="page",
                source="opgg_mcp",
                **_stat(b),
            )
        )

    start = None
    if d.starter_items:
        first, *rest = [
            ItemSetStat(item_ids=s.ids, **_stat(s))
            for s in sorted(d.starter_items, key=lambda s: s.play, reverse=True)
        ]
        start = StartPick(**first.model_dump(), alternatives=rest)

    boots = None
    single_boots = [b for b in d.boots if len(b.ids) == 1]
    if single_boots:
        first_boot, *other = [
            ItemStat(item_id=b.ids[0], **_stat(b))
            for b in sorted(single_boots, key=lambda b: b.play, reverse=True)
        ]
        boots = BootsPick(**first_boot.model_dump(), alternatives=other)

    depths = sorted(d.single_items, key=lambda x: x.depth)[:CORE_SLOTS]
    slots = [[i for i in dp.items if len(i.ids) == 1] for dp in depths]
    core = [
        CoreSlot(
            item_id=pick.ids[0],
            slot=n,
            pick_rate=pick.pick_rate,
            alternatives=[ItemStat(item_id=o.ids[0], **_stat(o)) for o in others],
            **_stat(pick),
        )
        for n, (pick, others) in enumerate(
            pick_order(slots, key=lambda i: i.ids[0], games=lambda i: i.play), 1
        )
    ]

    taken = {c.item_id for c in core} | ({boots.item_id} if boots else set())
    situational: list[ItemStat] = []
    for it in d.last_items:
        if len(it.ids) == 1 and it.ids[0] not in taken:
            taken.add(it.ids[0])
            situational.append(ItemStat(item_id=it.ids[0], **_stat(it)))

    plays = sum(p.play for p in d.rune_pages)
    wins = sum(p.win for p in d.rune_pages)
    return MatchupData(
        champion_id=champion_id,
        vs_champion_id=vs_champion_id,
        position=position,
        source="opgg_mcp",
        patch=patch,
        tier=tier,
        summary=Stat(win_rate=ratio(wins, plays), games=plays),
        runes_options=options,
        arsenal=Arsenal(
            source="opgg_mcp", start=start, boots=boots, core_order=core, situational=situational
        ),
    )


class OpggMatchupProvider:
    name = "opgg_mcp"
    breaker_name = "opgg_matchup"
    fixed_tier: str | None = "all"

    def __init__(self, static: StaticDataLoader, call_tool: ToolCaller | None = None) -> None:
        self._static = static
        self._call = call_tool or mcp_tool_caller()

    async def get_matchup(
        self,
        champion_id: int,
        position: Position,
        vs_champion_id: int,
        tier: str,
        patch: str,
    ) -> MatchupData:
        static = await self._static.load(patch)
        args = {
            "position": _POSITIONS[position],
            "my_champion": static.champion(champion_id).opgg_name,
            "opponent_champion": static.champion(vs_champion_id).opgg_name,
            "lang": "en_US",
            "client_app": f"draftsage/{__version__}",
        }
        text = await self._call(TOOL, args)
        try:
            raw = parse_compact(text)
        except ValueError as e:
            raise ProviderError(f"OP.GG: resposta ilegivel: {e}", trip=True) from e
        return parse_guide(
            raw,
            champion_id=champion_id,
            vs_champion_id=vs_champion_id,
            position=position,
            patch=patch,
        )
