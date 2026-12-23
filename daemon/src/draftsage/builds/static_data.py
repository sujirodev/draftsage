# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Dados estaticos por patch: DDragon (versoes) e CommunityDragon (campeoes, runas, feiticos e
itens).

Cache em disco em `<raiz>\\static\\<patch>\\*.json` (00-visao-geral C-03), um download por patch.
"""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx2
from pydantic import BaseModel, TypeAdapter

from draftsage.builds.provider import ProviderError
from draftsage.config.settings import atomic_write_text
from draftsage.obs.logging import get_logger

log = get_logger(__name__)

DDRAGON_VERSIONS_URL = "https://ddragon.leagueoflegends.com/api/versions.json"
CDRAGON_URL = (
    "https://raw.communitydragon.org/{patch}/plugins/rcp-be-lol-game-data/global/default/v1/"
    "{name}.json"
)
FILES = ("champion-summary", "perkstyles", "summoner-spells", "items")

# Slugs do Lolalytics/Mobalytics que nao seguem "nome em minusculas so com letras e digitos".
_SLUG_OVERRIDES = {"nunuwillump": "nunu"}


def short_patch(version: str) -> str:
    """'16.24.1' -> '16.24'."""
    major, minor, *_ = version.split(".")
    return f"{int(major)}.{int(minor)}"


@dataclass(frozen=True)
class Champion:
    id: int
    name: str
    alias: str  # chave interna (ex.: MonkeyKing para Wukong)

    @property
    def slug(self) -> str:
        s = re.sub(r"[^a-z0-9]", "", self.name.lower())
        return _SLUG_OVERRIDES.get(s, s)

    @property
    def opgg_name(self) -> str:
        """UPPER_SNAKE_CASE pedido pelas tools do OP.GG MCP (ex.: MONKEY_KING)."""
        return re.sub(r"(?<=[a-z])(?=[A-Z])", "_", self.alias).upper()


@dataclass(frozen=True)
class StaticData:
    patch: str
    champions: dict[int, Champion]
    perk_styles: dict[int, int]  # perk -> estilo (sem fragmentos de status)
    stat_mod_ids: frozenset[int]
    spells: dict[int, str]
    items: dict[int, str]
    boots: frozenset[int] = frozenset()  # categoria "Boots" do items.json (spec 05 V-M7)

    def champion(self, champion_id: int) -> Champion:
        try:
            return self.champions[champion_id]
        except KeyError as e:
            raise ProviderError(f"campeao {champion_id} ausente no patch {self.patch}") from e

    def rune_styles(self, perk_ids: list[int]) -> tuple[int, int]:
        """Estilos primario e secundario a partir de 9 perks (4 + 2 + 3 fragmentos)."""
        try:
            return self.perk_styles[perk_ids[0]], self.perk_styles[perk_ids[4]]
        except (KeyError, IndexError) as e:
            raise ProviderError(f"runas desconhecidas: {perk_ids}") from e

    @classmethod
    def from_raw(cls, patch: str, raw: dict[str, Any]) -> StaticData:
        champs = _CHAMPS.validate_python(raw["champion-summary"])
        styles = _Styles.model_validate(raw["perkstyles"]).styles
        perk_styles: dict[int, int] = {}
        stat_mods: set[int] = set()
        for st in styles:
            for slot in st.slots:
                if slot.type == "kStatMod":
                    stat_mods.update(slot.perks)
                else:
                    for p in slot.perks:
                        perk_styles[p] = st.id
        items = _ITEMS.validate_python(raw["items"])
        return cls(
            patch=patch,
            champions={c.id: Champion(c.id, c.name, c.alias) for c in champs if c.id > 0},
            perk_styles=perk_styles,
            stat_mod_ids=frozenset(stat_mods),
            spells={s.id: s.name for s in _NAMED.validate_python(raw["summoner-spells"])},
            items={i.id: i.name for i in items},
            boots=frozenset(i.id for i in items if "Boots" in i.categories),
        )


class _ChampRaw(BaseModel):
    id: int
    name: str
    alias: str


class _NamedRaw(BaseModel):
    id: int
    name: str


class _ItemRaw(_NamedRaw):
    categories: list[str] = []


class _SlotRaw(BaseModel):
    type: str
    perks: list[int]


class _StyleRaw(BaseModel):
    id: int
    slots: list[_SlotRaw]


class _Styles(BaseModel):
    styles: list[_StyleRaw]


_CHAMPS = TypeAdapter(list[_ChampRaw])
_NAMED = TypeAdapter(list[_NamedRaw])
_ITEMS = TypeAdapter(list[_ItemRaw])


class StaticDataLoader:
    def __init__(self, client: httpx2.AsyncClient, cache_dir: Path) -> None:
        self._client = client
        self._dir = cache_dir
        self._loaded: dict[str, StaticData] = {}
        self._lock = asyncio.Lock()

    async def patches(self) -> list[str]:
        """Patches 'MAJOR.MINOR' do mais novo ao mais antigo. Sem rede, usa a copia em disco."""
        path = self._dir / "versions.json"
        try:
            r = await self._client.get(DDRAGON_VERSIONS_URL)
            r.raise_for_status()
            versions = TypeAdapter(list[str]).validate_python(r.json())
            await asyncio.to_thread(atomic_write_text, path, json.dumps(versions))
        except (httpx2.HTTPError, ValueError) as e:
            if not path.exists():
                raise ProviderError(f"versions.json indisponivel: {e}") from e
            log.warning("static.versions_offline", error=str(e))
            text = await asyncio.to_thread(path.read_text, encoding="utf-8")
            versions = TypeAdapter(list[str]).validate_json(text)
        out: list[str] = []
        for v in versions:
            if re.match(r"^\d+\.\d+", v):
                p = short_patch(v)
                if p not in out:
                    out.append(p)
        return out

    async def load(self, patch: str) -> StaticData:
        async with self._lock:
            if patch not in self._loaded:
                raw: dict[str, Any] = {}
                fresh: list[str] = []
                for name in FILES:
                    raw[name], downloaded = await self._file(patch, name)
                    if downloaded:
                        fresh.append(name)
                data = StaticData.from_raw(patch, raw)  # valida antes de gravar o cache
                for name in fresh:
                    text = json.dumps(raw[name], ensure_ascii=False)
                    await asyncio.to_thread(
                        atomic_write_text, self._dir / patch / f"{name}.json", text
                    )
                self._loaded[patch] = data
            return self._loaded[patch]

    async def _file(self, patch: str, name: str) -> tuple[Any, bool]:
        path = self._dir / patch / f"{name}.json"
        if path.exists():
            return json.loads(await asyncio.to_thread(path.read_text, encoding="utf-8")), False
        try:
            r = await self._client.get(CDRAGON_URL.format(patch=patch, name=name))
            r.raise_for_status()
            return r.json(), True
        except (httpx2.HTTPError, ValueError) as e:
            raise ProviderError(f"CommunityDragon {patch}/{name}: {e}") from e
