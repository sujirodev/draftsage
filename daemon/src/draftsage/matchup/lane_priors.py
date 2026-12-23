# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Distribuicao de rota por campeao (spec 05 6.1, ADR-M06), em fracoes 0..1 por rota da LCU.

Ordem: OP.GG MCP `lol_list_lane_meta_champions` (1 chamada por patch, ~173 campeoes, rotas com
poucos jogos somem) -> Lolalytics `nav.lanes` (1 requisicao por campeao ausente) -> Meraki
`championrates.json` (parado no patch 16.3, ultimo recurso). Cache por patch em memoria e na
tabela `lane_prior_cache`. Nome OP.GG -> id pelo `champion-summary` da CommunityDragon.
"""

from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable, Iterable
from datetime import datetime, timedelta
from functools import partial
from typing import Any, TypedDict

import httpx2
from aiolimiter import AsyncLimiter
from pydantic import BaseModel, ConfigDict, ValidationError

from draftsage import __version__
from draftsage.builds.opgg_mcp import ToolCaller, parse_compact
from draftsage.builds.provider import ProviderError
from draftsage.builds.static_data import StaticData, StaticDataLoader
from draftsage.config.settings import Settings
from draftsage.core.clock import Clock
from draftsage.obs.logging import get_logger
from draftsage.storage.db import Database

log = get_logger(__name__)

Fractions = dict[str, float]


class LaneStat(TypedDict):
    champion_id: int
    games: int
    win_rate: float
    pick_rate: float | None
    role_rate: float


OPGG_TOOL = "lol_list_lane_meta_champions"
OPGG_SOURCE = "opgg_lane_meta"  # payload {"fractions", "stats"}; "opgg_mcp" guardava so fracoes
_OPGG_POS = {
    "top": "top",
    "jungle": "jungle",
    "mid": "middle",
    "adc": "bottom",
    "support": "utility",
}
OPGG_FIELDS = [
    f"data.positions.{p}[].{{champion,role_rate,pick_rate,play,win_rate,is_rip}}" for p in _OPGG_POS
]
LOLALYTICS_URL = "https://a1.lolalytics.com/mega/"
_LOLA_POS = {
    "top": "top",
    "jungle": "jungle",
    "middle": "middle",
    "bottom": "bottom",
    "support": "utility",
}
MERAKI_URL = "https://cdn.merakianalytics.com/riot/lol/resources/latest/en-US/championrates.json"
_MERAKI_POS = {
    "TOP": "top",
    "JUNGLE": "jungle",
    "MIDDLE": "middle",
    "BOTTOM": "bottom",
    "UTILITY": "utility",
}


class _M(BaseModel):
    model_config = ConfigDict(extra="ignore")


class _MetaRow(_M):
    champion: str
    role_rate: float
    play: int | None = None
    win_rate: float | None = None
    pick_rate: float | None = None


class _MetaData(_M):
    positions: dict[str, list[_MetaRow]]


class _Meta(_M):
    data: _MetaData


class _Nav(_M):
    lanes: dict[str, float]


class _NavBody(_M):
    nav: _Nav


class _Meraki(_M):
    data: dict[str, dict[str, dict[str, float]]]


def normalize(name: str) -> str:
    """'Nunu & Willump' -> 'nunuwillump'; 'Dr. Mundo' -> 'drmundo'; "Cho'Gath" -> 'chogath'."""
    return re.sub(r"[^a-z0-9]", "", name.lower())


def name_index(static: StaticData) -> dict[str, int]:
    idx: dict[str, int] = {}
    for c in static.champions.values():
        idx[normalize(c.name)] = c.id
    for c in static.champions.values():
        idx.setdefault(normalize(c.alias), c.id)
    return idx


def parse_lane_meta(raw: Any, index: dict[str, int]) -> tuple[dict[int, Fractions], list[str]]:
    meta = _Meta.model_validate(raw)
    out: dict[int, Fractions] = {}
    unmapped: list[str] = []
    for pos, rows in meta.data.positions.items():
        lane = _OPGG_POS.get(pos)
        if lane is None:
            continue
        for row in rows:
            cid = index.get(normalize(row.champion))
            if cid is None:
                unmapped.append(row.champion)
                continue
            out.setdefault(cid, {})[lane] = row.role_rate
    return out, sorted(set(unmapped))


def parse_lane_stats(raw: Any, index: dict[str, int]) -> dict[str, list[LaneStat]]:
    """Estatisticas por rota da LCU (jogos, vitoria, pick e fracao da rota) da mesma resposta."""
    meta = _Meta.model_validate(raw)
    out: dict[str, list[LaneStat]] = {}
    for pos, rows in meta.data.positions.items():
        lane = _OPGG_POS.get(pos)
        if lane is None:
            continue
        for row in rows:
            cid = index.get(normalize(row.champion))
            if cid is None or row.play is None or row.win_rate is None:
                continue
            stat: LaneStat = {
                "champion_id": cid,
                "games": row.play,
                "win_rate": row.win_rate,
                "pick_rate": row.pick_rate,
                "role_rate": row.role_rate,
            }
            out.setdefault(lane, []).append(stat)
    return out


def parse_nav(raw: Any) -> Fractions | None:
    if isinstance(raw, dict) and raw.get("status") == 404 and "nav" not in raw:
        return None
    lanes = _NavBody.model_validate(raw).nav.lanes
    return {_LOLA_POS[k]: v / 100 for k, v in lanes.items() if k in _LOLA_POS}


def parse_meraki(raw: Any) -> dict[int, Fractions]:
    out: dict[int, Fractions] = {}
    for cid, roles in _Meraki.model_validate(raw).data.items():
        rates = {
            _MERAKI_POS[r]: v.get("playRate", 0.0) for r, v in roles.items() if r in _MERAKI_POS
        }
        total = sum(rates.values())
        if total > 0 and cid.isdigit():
            out[int(cid)] = {r: v / total for r, v in rates.items()}
    return out


class LanePriors:
    def __init__(
        self,
        static: StaticDataLoader,
        clock: Clock,
        settings: Callable[[], Settings],
        *,
        db: Database | None = None,
        call_tool: ToolCaller | None = None,
        client: httpx2.AsyncClient | None = None,
        lolalytics_limiter: AsyncLimiter | None = None,
    ) -> None:
        self._static = static
        self._clock = clock
        self._settings = settings
        self._db = db
        self._call = call_tool
        self._client = client
        self._limiter = lolalytics_limiter or AsyncLimiter(1, 1)
        self._mem: dict[tuple[str, str, int], tuple[datetime, Any]] = {}
        self._failed: dict[tuple[str, str, int], float] = {}
        self.requests: dict[str, int] = {OPGG_SOURCE: 0, "lolalytics": 0, "meraki": 0}

    async def get(self, patch: str, champion_ids: Iterable[int]) -> dict[int, Fractions]:
        """Fracoes por rota dos campeoes pedidos; campeao sem dado em nenhuma fonte fica de fora
        (o preditor usa uniforme)."""
        wanted = [c for c in dict.fromkeys(champion_ids) if c > 0]
        out: dict[int, Fractions] = {}
        if not wanted:
            return out
        # Respeita as fontes desligadas (opcao do instalador e PRIVACY.md): sem nenhuma, nada sai.
        src = self._settings().matchup.sources
        call = self._call if src.opgg_mcp else None
        client = self._client if (src.lolalytics or src.opgg_mcp or src.mobalytics) else None
        if call is not None:
            opgg = await self._opgg(call, patch)
            for cid in wanted:
                if opgg and str(cid) in opgg["fractions"]:
                    out[cid] = opgg["fractions"][str(cid)]
        if client is None:
            return out
        for cid in wanted:
            if cid not in out and src.lolalytics:
                fetch = partial(self._fetch_nav, client, patch, cid)
                nav = await self._cached("lolalytics", patch, cid, fetch)
                if nav:
                    out[cid] = nav
        if any(c not in out for c in wanted):
            meraki = await self._cached("meraki", patch, 0, lambda: self._fetch_meraki(client))
            for cid in wanted:
                if cid not in out and meraki and str(cid) in meraki:
                    out[cid] = meraki[str(cid)]
        return out

    async def table(self, patch: str) -> dict[int, Fractions]:
        """Fracoes de todos os campeoes de uma vez (OP.GG; sem ela, Meraki). Vazio = sem dado."""
        src = self._settings().matchup.sources
        if src.opgg_mcp and self._call is not None:
            opgg = await self._opgg(self._call, patch)
            if opgg and opgg["fractions"]:
                return {int(k): v for k, v in opgg["fractions"].items()}
        client = self._client if (src.lolalytics or src.opgg_mcp or src.mobalytics) else None
        if client is None:
            return {}
        meraki = await self._cached("meraki", patch, 0, lambda: self._fetch_meraki(client))
        return {int(k): v for k, v in (meraki or {}).items()}

    async def lane_stats(self, patch: str, position: str) -> list[LaneStat]:
        """Campeoes da rota com jogos, vitoria e pick (OP.GG lane meta); vazio sem a fonte."""
        if not self._settings().matchup.sources.opgg_mcp or self._call is None:
            return []
        opgg = await self._opgg(self._call, patch)
        return list((opgg or {}).get("stats", {}).get(position, []))

    async def _opgg(self, call: ToolCaller, patch: str) -> Any:
        payload = await self._cached(OPGG_SOURCE, patch, 0, lambda: self._fetch_opgg(call, patch))
        if payload is None and self._db is not None:
            # Sem rede: a ultima lane meta gravada, de qualquer patch e idade (bans nunca vazios).
            row = await self._db.fetchone(
                "SELECT payload FROM lane_prior_cache WHERE source=? AND champion_id=0 "
                "ORDER BY fetched_at DESC LIMIT 1",
                (OPGG_SOURCE,),
            )
            payload = json.loads(row["payload"]) if row is not None else None
        return payload

    async def _cached(
        self, source: str, patch: str, cid: int, fetch: Callable[[], Awaitable[Any]]
    ) -> Any:
        key = (source, patch, cid)
        ttl = timedelta(hours=self._settings().matchup.prior_ttl_h)
        now = self._clock.now()
        hit = self._mem.get(key)
        if hit is not None and now - hit[0] < ttl:
            return hit[1]
        if self._db is not None:
            row = await self._db.fetchone(
                "SELECT payload, fetched_at FROM lane_prior_cache WHERE source=? AND patch=? "
                "AND champion_id=?",
                key,
            )
            if row is not None:
                fetched = datetime.fromisoformat(row["fetched_at"])
                if now - fetched < ttl:
                    payload = json.loads(row["payload"])
                    self._mem[key] = (fetched, payload)
                    return payload
        failed = self._failed.get(key)
        if failed is not None and self._clock.monotonic() < failed:
            return None
        self.requests[source] += 1
        try:
            payload = await fetch()
        except (ProviderError, ValidationError, httpx2.HTTPError, ValueError) as e:
            minutes = self._settings().matchup.negative_ttl_min
            self._failed[key] = self._clock.monotonic() + minutes * 60
            log.warning("matchup.prior_failed", source=source, champion_id=cid, error=str(e)[:200])
            return None
        self._mem[key] = (now, payload)
        if self._db is not None and payload is not None:
            await self._db.execute(
                "INSERT OR REPLACE INTO lane_prior_cache (source, patch, champion_id, payload, "
                "fetched_at) VALUES (?, ?, ?, ?, ?)",
                (*key, json.dumps(payload), now.isoformat()),
            )
        return payload

    async def _fetch_opgg(self, call: ToolCaller, patch: str) -> dict[str, Any]:
        static = await self._static.load(patch)
        args = {
            "position": "all",
            "desired_output_fields": OPGG_FIELDS,
            "client_app": f"draftsage/{__version__}",
        }
        text = await call(OPGG_TOOL, args)
        raw = parse_compact(text)
        index = name_index(static)
        fractions, unmapped = parse_lane_meta(raw, index)
        if unmapped:
            log.info("matchup.prior_unmapped", names=unmapped)
        return {
            "fractions": {str(k): v for k, v in fractions.items()},
            "stats": parse_lane_stats(raw, index),
        }

    async def _fetch_nav(
        self, client: httpx2.AsyncClient, patch: str, champion_id: int
    ) -> Fractions | None:
        static = await self._static.load(patch)
        params = {
            "ep": "build-full",
            "v": "1",
            "patch": patch,
            "c": static.champion(champion_id).slug,
            "lane": "middle",  # nav.lanes nao depende da rota pedida (fixtures de 2026-12-22)
            "tier": self._settings().builds.tier,
            "queue": "ranked",
            "region": "all",
        }
        async with self._limiter:
            r = await client.get(LOLALYTICS_URL, params=params)
            r.raise_for_status()
        return parse_nav(r.json())

    async def _fetch_meraki(self, client: httpx2.AsyncClient) -> dict[str, Fractions]:
        r = await client.get(MERAKI_URL)
        r.raise_for_status()
        return {str(k): v for k, v in parse_meraki(r.json()).items()}
