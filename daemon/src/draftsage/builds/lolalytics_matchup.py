# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Lolalytics, matchup (spec 05 5.2.1): host a3, `ep=build-full` com `vs`/`vslane`.

Verificado em 2026-12-22: so o host a3 filtra por adversario (a1 devolve `{"status":404}`);
sem dados tambem vem HTTP 200 com `{"status":404}`; endpoint invalido vem HTTP 200 com
`print_r` do PHP e "invalid end point". `lane=all` devolve confronto cruzado e e recusado.

As listas da raiz `item1..item5`, `boots` e `startSet` vem como `[id, wr%, pick%, n, X]`
(`X` nao confirmado, nao usado); o WR das runas da Lolalytics e da keystone (ADR-M03).
"""

from __future__ import annotations

from typing import Any

import httpx2
from aiolimiter import AsyncLimiter
from pydantic import BaseModel, ConfigDict

from draftsage.builds.lolalytics import _LANES
from draftsage.builds.matchup_models import (
    Arsenal,
    BootsPick,
    CoreSlot,
    ItemSetStat,
    ItemStat,
    MatchupData,
    PerkStat,
    RuneOption,
    StartPick,
    Stat,
    pct,
)
from draftsage.builds.matchup_provider import pick_order
from draftsage.builds.models import Position
from draftsage.builds.provider import NoBuildData, ProviderError
from draftsage.builds.static_data import StaticData, StaticDataLoader

URL = "https://{host}.lolalytics.com/mega/"
CORE_SLOTS = 5


class _M(BaseModel):
    model_config = ConfigDict(extra="ignore")


class _Header(_M):
    lane: str
    vsLane: str
    n: int
    wr: float


class _RuneSet(_M):
    pri: list[int]
    sec: list[int]
    mod: list[int]


class _Runes(_M):
    wr: float
    n: int
    set: _RuneSet


class _Slot(_M):
    id: int
    n: int
    wr: float


class _Items(_M):
    item1: _Slot | None = None
    item2: _Slot | None = None
    item3: _Slot | None = None
    item4: list[_Slot] = []
    item5: list[_Slot] = []
    item6: list[_Slot] = []


class _Side(_M):
    runes: _Runes
    items: _Items


class _Summary(_M):
    pick: _Side
    win: _Side


class _RuneStats(_M):
    stats: dict[str, list[list[float]]] = {}


class _Matchup(_M):
    header: _Header
    summary: _Summary
    runes: _RuneStats = _RuneStats()
    startSet: list[tuple[str, float, float, int]] = []
    boots: list[list[float]] = []
    item1: list[list[float]] = []
    item2: list[list[float]] = []
    item3: list[list[float]] = []
    item4: list[list[float]] = []
    item5: list[list[float]] = []


def build_params(slug: str, lane: str, vs_slug: str, tier: str, patch: str) -> dict[str, str]:
    """Query do matchup. `lane` e `vslane` sempre iguais e explicitos; `all` e recusado."""
    if lane not in _LANES.values():
        raise ValueError(f"rota invalida para matchup: {lane!r}")
    return {
        "ep": "build-full",
        "v": "1",
        "patch": patch,
        "c": slug,
        "lane": lane,
        "vs": vs_slug,
        "vslane": lane,
        "tier": tier,
        "queue": "ranked",
    }


def check_body(payload: Any) -> None:
    """Respostas 200 que nao sao dado (RNF-M07).

    Confronto raro (ex.: Thresh top vs Yasuo, n=8) vem com `header` e sem `summary`: e "sem
    dados" daquele confronto, nao formato quebrado (AJ-11).
    """
    if not isinstance(payload, dict):
        return
    if payload.get("status") == 404 and "header" not in payload:
        raise NoBuildData("Lolalytics sem dados para o confronto")
    if "header" in payload and not payload.get("summary"):
        raise NoBuildData("Lolalytics sem summary para o confronto (amostra pequena)")


def _item(row: list[float]) -> ItemStat:
    return ItemStat(item_id=int(row[0]), win_rate=pct(row[1]), games=int(row[3]))


def parse_matchup(
    payload: Any,
    static: StaticData,
    *,
    champion_id: int,
    vs_champion_id: int,
    position: Position,
    tier: str,
    patch: str,
) -> MatchupData:
    check_body(payload)
    lane = _LANES[position]
    m = _Matchup.model_validate(payload)
    if m.header.lane != lane or m.header.vsLane != lane:
        raise NoBuildData(
            f"Lolalytics devolveu {m.header.lane} vs {m.header.vsLane}, pedido {lane}"
        )

    options: list[RuneOption] = []
    seen: set[tuple[int, ...]] = set()
    for key, label, side in (
        ("pick", "Mais escolhida", m.summary.pick),
        ("win", "Mais vitoriosa", m.summary.win),
    ):
        r = side.runes
        perks = r.set.pri + r.set.sec + r.set.mod
        if len(perks) != 9 or tuple(perks) in seen:
            continue
        seen.add(tuple(perks))
        primary, sub = static.rune_styles(perks)
        options.append(
            RuneOption(
                id=f"lolalytics:{key}",
                label=label,
                primary_style_id=primary,
                sub_style_id=sub,
                perk_ids=perks,
                win_rate=pct(r.wr),
                games=r.n,
                basis="keystone",
                source="lolalytics",
                perks=_perk_stats(r.set.pri, m.runes.stats),
            )
        )

    start = None
    # startSet pode vir com pedaco vazio ("1055_2003_"): ignora o vazio e descarta set sem item.
    start_sets = [
        ItemSetStat(item_ids=ids, win_rate=pct(s[1]), games=s[3])
        for s in sorted(m.startSet or [], key=lambda s: s[3], reverse=True)
        if (ids := [int(x) for x in str(s[0]).split("_") if x.strip()])
    ]
    if start_sets:
        first, *rest = start_sets
        start = StartPick(**first.model_dump(), alternatives=rest)

    boots = None
    if m.boots:
        first_boot, *other_boots = [
            _item(b) for b in sorted(m.boots, key=lambda b: b[3], reverse=True)
        ]
        pick_items = m.summary.pick.items
        order = [pick_items.item1, pick_items.item2, pick_items.item3]
        slot = next((i for i, s in enumerate(order, 1) if s and s.id == first_boot.item_id), None)
        boots = BootsPick(**first_boot.model_dump(), slot=slot, alternatives=other_boots)

    slots = [m.item1, m.item2, m.item3, m.item4, m.item5][:CORE_SLOTS]
    core: list[CoreSlot] = []
    for n, (row, others) in enumerate(
        pick_order(slots, key=lambda r: int(r[0]), games=lambda r: int(r[3])), 1
    ):
        core.append(
            CoreSlot(
                **_item(row).model_dump(),
                slot=n,
                pick_rate=pct(row[2]),
                alternatives=[_item(o) for o in others],
            )
        )

    taken = {c.item_id for c in core} | ({boots.item_id} if boots else set())
    situational: list[ItemStat] = []
    later = m.summary.pick.items
    for s in later.item4 + later.item5 + later.item6:
        if s.id not in taken:
            taken.add(s.id)
            situational.append(ItemStat(item_id=s.id, win_rate=pct(s.wr), games=s.n))

    return MatchupData(
        champion_id=champion_id,
        vs_champion_id=vs_champion_id,
        position=position,
        source="lolalytics",
        patch=patch,
        tier=tier,
        summary=Stat(win_rate=pct(m.header.wr), games=m.header.n),
        runes_options=options,
        arsenal=Arsenal(
            source="lolalytics", start=start, boots=boots, core_order=core, situational=situational
        ),
    )


def _perk_stats(perk_ids: list[int], stats: dict[str, list[list[float]]]) -> list[PerkStat]:
    # So a arvore primaria: a 1a entrada de runes.stats e o uso como primaria; a 2a (secundaria)
    # nao esta confirmada (V-M5) e os fragmentos tem chaves ambiguas (5008 e 5008f).
    out: list[PerkStat] = []
    for pid in perk_ids:
        rows = stats.get(str(pid))
        if rows and len(rows[0]) >= 3:
            out.append(PerkStat(perk_id=pid, win_rate=pct(rows[0][1]), games=int(rows[0][2])))
    return out


class LolalyticsMatchupProvider:
    name = "lolalytics"
    breaker_name = "lolalytics_matchup"
    fixed_tier: str | None = None

    def __init__(
        self,
        client: httpx2.AsyncClient,
        static: StaticDataLoader,
        limiter: AsyncLimiter | None = None,
        host: str = "a3",
    ) -> None:
        self._client = client
        self._static = static
        self._limiter = limiter or AsyncLimiter(1, 1)  # compartilhado com o LolalyticsProvider
        self._host = host

    async def get_matchup(
        self,
        champion_id: int,
        position: Position,
        vs_champion_id: int,
        tier: str,
        patch: str,
    ) -> MatchupData:
        static = await self._static.load(patch)
        params = build_params(
            static.champion(champion_id).slug,
            _LANES[position],
            static.champion(vs_champion_id).slug,
            tier,
            patch,
        )
        async with self._limiter:
            try:
                r = await self._client.get(URL.format(host=self._host), params=params)
                r.raise_for_status()
                text = r.text
            except httpx2.HTTPError as e:
                raise ProviderError(f"Lolalytics a3: {e}") from e
        if "invalid end point" in text:
            raise ProviderError("Lolalytics a3: invalid end point", trip=True)
        try:
            payload = r.json()
        except ValueError as e:
            raise ProviderError(f"Lolalytics a3: resposta nao e JSON: {e}", trip=True) from e
        return parse_matchup(
            payload,
            static,
            champion_id=champion_id,
            vs_champion_id=vs_champion_id,
            position=position,
            tier=tier,
            patch=patch,
        )
