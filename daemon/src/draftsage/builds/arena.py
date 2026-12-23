# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Dados da Arena (AJ-25): tier list, duplas, augments e itens pela Lolalytics.

Verificado em 2026-12-22 (docs/pesquisa/fontes-por-modo.md):

- `GET https://a1.lolalytics.com/mega/?ep=arena-full&v=1&patch=16.24&c=<slug>&tier=<tier>
  &region=all` (sem `lane` e sem `queue`): `header` (`n`, `wr` = taxa de top 3 de 6 times),
  `team_h`/`team.middle` (`[id, wr, d1, d2, pr, n]`, WR por parceiro de dupla; a chave
  `middle` e ficticia), `augment.augment0..4` (`[id, wr, pr, n]`, id 0 = sem augment),
  `startItem`, `items`, `prismatic` e `builtItemSet3` (`["id_id_id", wr, pr, n]`).
- Tier list: so no HTML com SSR (`https://lolalytics.com/lol/tierlist/arena/`). O estado Qwik
  (`<script type="qwik/json">`, `objs` com referencias base 36) tem um objeto com `queue`
  (1750), `avgWr` e `cid`, e `cid` mapeia o id do campeao para a linha
  `{rank, tier, wr, avgWrDelta, pr, games, br}`. Parse fragil: se mudar, a Arena cai para
  "sem dados" sem afetar o resto.

Uma fonte so (endpoint nao documentado, uso pessoal, 1 req/s). Cache em memoria por
(modo, patch, tier, campeao), separado do cache de builds do Rift/ARAM.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any, Protocol

import httpx2
from aiolimiter import AsyncLimiter
from pydantic import BaseModel, ConfigDict, Field

from draftsage.builds.provider import NoBuildData, ProviderError, ProviderUnavailable
from draftsage.builds.static_data import StaticDataLoader
from draftsage.core.clock import Clock
from draftsage.obs.logging import get_logger

log = get_logger(__name__)

MEGA_URL = "https://a1.lolalytics.com/mega/"
TIERLIST_URL = "https://lolalytics.com/lol/tierlist/arena/"
_QWIK = re.compile(r'<script type="qwik/json">(.*?)</script>', re.S)
MAX_DUOS = 10
MAX_AUGMENTS = 6
NEGATIVE_TTL_S = 120.0


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ArenaTierRow(_Frozen):
    champion_id: int = Field(gt=0)
    win_rate: float = Field(ge=0, le=1)  # top 3 de 6 times
    games: int = Field(ge=0)
    pick_rate: float | None = None
    rank: int | None = None


class ArenaDuo(_Frozen):
    champion_id: int = Field(gt=0)
    win_rate: float = Field(ge=0, le=1)
    games: int = Field(ge=0)
    pick_rate: float | None = None


class ArenaAugment(_Frozen):
    augment_id: int = Field(gt=0)
    slot: int = Field(ge=1)  # 1 a 5 (augment0..4 da fonte)
    win_rate: float = Field(ge=0, le=1)
    pick_rate: float | None = None
    games: int = Field(ge=0)


class ArenaItems(_Frozen):
    start: list[int] = Field(default_factory=list)
    core: list[int] = Field(default_factory=list)
    prismatic: list[int] = Field(default_factory=list)
    situational: list[int] = Field(default_factory=list)


class ArenaChampion(_Frozen):
    champion_id: int = Field(gt=0)
    patch: str
    tier: str
    games: int = Field(ge=0)
    win_rate: float = Field(ge=0, le=1)
    duos: list[ArenaDuo] = Field(default_factory=list)  # melhores parceiros, por WR
    augments: list[ArenaAugment] = Field(default_factory=list)
    items: ArenaItems = Field(default_factory=ArenaItems)
    source: str = "lolalytics"


# Parse ---------------------------------------------------------------------------------------


def _rows(value: Any) -> list[list[Any]]:
    return [r for r in value or [] if isinstance(r, list) and r]


def _num(row: list[Any], i: int) -> float:
    v = row[i] if len(row) > i else 0
    return float(v) if isinstance(v, int | float) and not isinstance(v, bool) else 0.0


def _top_ids(rows: list[list[Any]], n: int, skip: set[int] | None = None) -> list[int]:
    """Ids na ordem de pick (3a coluna), sem o id 0 (sem item) nem os ja usados."""
    seen = set(skip or ())
    out: list[int] = []
    for r in sorted(rows, key=lambda r: -_num(r, 2)):
        cid = int(r[0]) if isinstance(r[0], int) else 0
        if cid > 0 and cid not in seen and _num(r, 2) < 99.5:  # 3348 (100%) e o sentinela
            seen.add(cid)
            out.append(cid)
        if len(out) >= n:
            break
    return out


def parse_arena_full(payload: Any, champion_id: int, patch: str, tier: str) -> ArenaChampion:
    """`ep=arena-full` -> ArenaChampion. Levanta ProviderError se o formato mudou."""
    if not isinstance(payload, dict) or not isinstance(payload.get("header"), dict):
        raise ProviderError("Lolalytics arena-full sem header", trip=True)
    header = payload["header"]
    games = int(header.get("n") or 0)
    if games <= 0:
        raise NoBuildData(f"Lolalytics sem dados de Arena para {champion_id}")
    cols = payload.get("team_h") or ["id", "wr", "d1", "d2", "pr", "n"]
    idx = {name: i for i, name in enumerate(cols)}
    team = payload.get("team") or {}
    team_rows = [r for lane in team.values() for r in _rows(lane)] if isinstance(team, dict) else []
    duos = sorted(
        (
            ArenaDuo(
                champion_id=int(r[idx["id"]]),
                win_rate=_num(r, idx["wr"]) / 100,
                games=int(_num(r, idx["n"])),
                pick_rate=_num(r, idx["pr"]) / 100,
            )
            for r in team_rows
            if isinstance(r[idx["id"]], int) and r[idx["id"]] > 0
        ),
        key=lambda d: (-d.win_rate, d.champion_id),
    )
    augments: list[ArenaAugment] = []
    raw_aug = payload.get("augment") or {}
    for slot in range(5):
        rows = _rows(raw_aug.get(f"augment{slot}") if isinstance(raw_aug, dict) else None)
        for r in rows:
            aid = r[0] if isinstance(r[0], int) else 0
            if aid > 0:
                augments.append(
                    ArenaAugment(
                        augment_id=aid,
                        slot=slot + 1,
                        win_rate=_num(r, 1) / 100,
                        pick_rate=_num(r, 2) / 100,
                        games=int(_num(r, 3)),
                    )
                )
    start = _top_ids(_rows(payload.get("startItem")), 1)
    core: list[int] = []
    sets = _rows(payload.get("builtItemSet3"))
    if sets and isinstance(sets[0][0], str):
        best = max(sets, key=lambda r: _num(r, 2))
        core = [int(x) for x in str(best[0]).split("_") if x.isdigit()]
    prismatic = _top_ids(_rows(payload.get("prismatic")), 3)
    situational = _top_ids(_rows(payload.get("items")), 6, set(start + core + prismatic))
    return ArenaChampion(
        champion_id=champion_id,
        patch=patch,
        tier=tier,
        games=games,
        win_rate=_num([header.get("wr")], 0) / 100,
        duos=duos,
        augments=augments,
        items=ArenaItems(start=start, core=core, prismatic=prismatic, situational=situational),
    )


def parse_tierlist_html(html: str) -> list[ArenaTierRow]:
    """Tier list da Arena no estado Qwik da pagina (ver docstring do modulo)."""
    m = _QWIK.search(html)
    if m is None:
        raise ProviderError("Lolalytics tier list sem estado qwik/json", trip=True)
    try:
        objs = json.loads(m.group(1))["objs"]
    except (ValueError, KeyError, TypeError) as e:
        raise ProviderError(f"Lolalytics tier list: qwik/json ilegivel: {e}", trip=True) from e

    def ref(v: Any) -> Any:
        if isinstance(v, str):
            try:
                return objs[int(v, 36)]
            except (ValueError, IndexError):
                return None
        return v

    root = next(
        (
            o
            for o in objs
            if isinstance(o, dict) and {"queue", "avgWr", "cid"} <= o.keys() and ref(o["queue"])
        ),
        None,
    )
    cid_map = ref(root["cid"]) if root is not None else None
    if not isinstance(cid_map, dict):
        raise ProviderError("Lolalytics tier list sem o mapa cid", trip=True)
    out: list[ArenaTierRow] = []
    for key, row_ref in cid_map.items():
        row = ref(row_ref)
        if not key.isdigit() or not isinstance(row, dict):
            continue
        fields = {k: ref(v) for k, v in row.items()}
        wr, games, pr = fields.get("wr"), fields.get("games"), fields.get("pr")
        if not isinstance(wr, int | float) or not isinstance(games, int):
            continue
        out.append(
            ArenaTierRow(
                champion_id=int(key),
                win_rate=float(wr) / 100,
                games=games,
                pick_rate=float(pr) / 100 if isinstance(pr, int | float) else None,
                rank=fields.get("rank") if isinstance(fields.get("rank"), int) else None,
            )
        )
    if not out:
        raise ProviderError("Lolalytics tier list vazia", trip=True)
    return sorted(out, key=lambda r: (-r.win_rate, r.champion_id))


# Fonte ---------------------------------------------------------------------------------------


class ArenaSource(Protocol):
    name: str

    async def tier_list(self, patch: str) -> list[ArenaTierRow]: ...

    async def champion(self, champion_id: int, patch: str, tier: str) -> ArenaChampion: ...


class LolalyticsArena:
    name = "lolalytics"

    def __init__(
        self,
        client: httpx2.AsyncClient,
        static: StaticDataLoader,
        limiter: AsyncLimiter | None = None,
    ) -> None:
        self._client = client
        self._static = static
        self._limiter = limiter or AsyncLimiter(1, 1)

    async def _get(self, url: str, params: dict[str, str] | None = None) -> httpx2.Response:
        async with self._limiter:
            try:
                r = await self._client.get(url, params=params)
                r.raise_for_status()
            except httpx2.HTTPError as e:
                raise ProviderError(f"Lolalytics Arena: {e}") from e
        return r

    async def tier_list(self, patch: str) -> list[ArenaTierRow]:
        # A pagina so mostra o patch atual; o chamador guarda pelo patch da LCU.
        return parse_tierlist_html((await self._get(TIERLIST_URL)).text)

    async def champion(self, champion_id: int, patch: str, tier: str) -> ArenaChampion:
        champ = (await self._static.load(patch)).champion(champion_id)
        params = {
            "ep": "arena-full",
            "v": "1",
            "patch": patch,
            "c": champ.slug,
            "tier": tier,
            "region": "all",
        }
        r = await self._get(MEGA_URL, params)
        try:
            payload = r.json()
        except ValueError as e:
            raise ProviderError(f"Lolalytics Arena: JSON invalido: {e}") from e
        return parse_arena_full(payload, champion_id, patch, tier)


class ArenaData:
    """Cache (modo arena, patch, tier, campeao) na frente da fonte; falha vira ProviderUnavailable.

    Pedidos iguais simultaneos dividem a mesma requisicao; falha fica em cache negativo curto.
    """

    def __init__(
        self,
        source: ArenaSource,
        clock: Clock,
        ttl_h: Callable[[], float] | float = 12,
        timeout_s: float = 8,
    ) -> None:
        self.source = source
        self._clock = clock
        self._ttl = ttl_h
        self._timeout_s = timeout_s
        self._cache: dict[tuple[Any, ...], tuple[datetime, Any]] = {}
        self._inflight: dict[tuple[Any, ...], asyncio.Future[Any]] = {}
        self.requests = 0

    def _fresh(self, at: datetime, ok: bool) -> bool:
        ttl = self._ttl() if callable(self._ttl) else self._ttl
        limit = timedelta(hours=ttl) if ok else timedelta(seconds=NEGATIVE_TTL_S)
        return self._clock.now() - at < limit

    async def _cached(self, key: tuple[Any, ...], load: Callable[[], Any]) -> Any:
        hit = self._cache.get(key)
        if hit is not None and self._fresh(hit[0], not isinstance(hit[1], Exception)):
            if isinstance(hit[1], Exception):
                raise ProviderUnavailable(str(hit[1]))
            return hit[1]
        running = self._inflight.get(key)
        if running is not None:
            return await asyncio.shield(running)
        fut: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        self._inflight[key] = fut
        try:
            self.requests += 1
            async with asyncio.timeout(self._timeout_s):
                value = await load()
        except Exception as e:  # fonte unica: qualquer falha vira "sem dados" (nao derruba)
            log.warning("arena.source_failed", source=self.source.name, key=key[:2], error=str(e))
            err = ProviderUnavailable(str(e) or type(e).__name__)
            self._cache[key] = (self._clock.now(), err)
            fut.set_exception(err)
            fut.exception()  # marcada como lida: quem nao esperava nao gera aviso
            raise err from e
        finally:
            self._inflight.pop(key, None)
        self._cache[key] = (self._clock.now(), value)
        fut.set_result(value)
        return value

    async def tier_list(self, patch: str) -> list[ArenaTierRow]:
        rows: list[ArenaTierRow] = await self._cached(
            ("arena", "tier", patch), lambda: self.source.tier_list(patch)
        )
        return rows

    async def champion(self, champion_id: int, patch: str, tier: str) -> ArenaChampion:
        if champion_id <= 0:
            raise ProviderUnavailable("sem campeao definido")
        data: ArenaChampion = await self._cached(
            ("arena", "champion", patch, tier, champion_id),
            lambda: self.source.champion(champion_id, patch, tier),
        )
        return data
