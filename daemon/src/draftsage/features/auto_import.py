# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Build do campeao atual na fatia `builds` e import automatico ao travar (RF-15).

Idempotente por `champSelectId + championId + rota + parte` (AJ-06): trocar de rota com o
campeao travado recarrega a build e reaplica runas, feiticos e item set da rota nova; a mesma
rota nao reaplica, e voltar a uma rota anterior reaplica a dela. O mesmo vale para o campeao
(trocas no ARAM): voltar ao campeao anterior reaplica a build dele. Um import superado por outra
troca para antes de escrever. A rota e a efetiva do matchup (`position_of`). O import manual
(`POST /v1/builds/apply`) usa o mesmo `Builds.proposals`.

Por modo (AJ-25): no Rift, build da rota (mapa 11); no ARAM, build de ARAM pela cadeia propria,
sem rota, com item set do mapa 12 e sem feiticos que nao existem la (Teleporte, Golpear); na
Arena e em modo desconhecido nao ha build aqui (a Arena tem `features/arena.py`). Campeao com
id <= 0 (o -3 da Arena) e "sem campeao": nenhuma fonte e consultada.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Callable, Sequence
from typing import Any

import structlog

from draftsage.builds.chain import BuildChain
from draftsage.builds.models import POSITIONS, BuildModel, Position
from draftsage.builds.provider import ProviderError, ProviderUnavailable
from draftsage.builds.static_data import StaticDataLoader
from draftsage.core.modes import effective
from draftsage.core.supervisor import Context
from draftsage.features.actions import ActionPipeline, ActionRejectedError, Proposal
from draftsage.features.item_sets import HOWLING_ABYSS, SUMMONERS_RIFT
from draftsage.features.registry import Registry
from draftsage.features.tasks import TaskSet

log = structlog.stdlib.get_logger(__name__)

PART_KIND = {"runes": "runes", "spells": "spells", "items": "item_sets"}
# Sem posicao (blind, custom, Practice Tool): tenta nesta ordem.
_FALLBACK_POSITIONS: tuple[Position, ...] = ("middle", "top", "jungle", "bottom", "utility")
BUILD_MODES = frozenset({"rift", "aram"})
NOT_IN_ARAM = frozenset({11, 12})  # Golpear e Teleporte nao existem no Abismo Uivante


class Builds:
    def __init__(
        self,
        ctx: Context,
        chain: BuildChain | None,
        static: StaticDataLoader | None,
        aram_chain: BuildChain | None = None,
    ) -> None:
        self.ctx = ctx
        self.chain = chain
        self.static = static
        self.aram_chain = aram_chain

    async def _patches(self) -> tuple[str, str | None]:
        current = self.ctx.state.snapshot.connection.patch
        known: list[str] = []
        if self.static is not None:
            try:
                known = await self.static.patches()
            except ProviderError as e:
                log.warning("builds.patches_unavailable", error=str(e))
        patch = current or (known[0] if known else None)
        if patch is None:
            raise ProviderUnavailable("patch atual desconhecido")
        older = known[known.index(patch) + 1] if patch in known[:-1] else None
        return patch, older

    async def get(
        self,
        champion_id: int,
        position: str | None = None,
        *,
        vs: int | None = None,
        tier: str | None = None,
        mode: str = "rift",
    ) -> BuildModel:
        if champion_id <= 0:
            raise ProviderUnavailable("sem campeao definido")
        if mode == "aram":
            if self.aram_chain is None:
                raise ProviderUnavailable("fontes de build de ARAM nao configuradas")
            patch, older = await self._patches()
            tier = tier or self.ctx.settings.builds.tier
            return await self.aram_chain.get_build(champion_id, None, tier, patch, None, older)
        if mode != "rift":
            raise ProviderUnavailable(f"sem build de {mode}")
        if self.chain is None:
            raise ProviderUnavailable("fontes de build nao configuradas")
        patch, older = await self._patches()
        tier = tier or self.ctx.settings.builds.tier
        positions: tuple[Position, ...] = (
            (position,) if position in POSITIONS else _FALLBACK_POSITIONS
        )
        for pos in positions:
            try:
                return await self.chain.get_build(champion_id, pos, tier, patch, vs, older)
            except ProviderUnavailable:
                continue
        raise ProviderUnavailable(f"nenhuma fonte com build para {champion_id}")

    async def title(self, build: BuildModel) -> str:
        name = str(build.champion_id)
        if self.static is not None:
            with contextlib.suppress(ProviderError):
                name = (await self.static.load(build.patch)).champion(build.champion_id).name
        return f"{name} {build.position or build.mode.upper()}"

    async def proposals(
        self,
        build: BuildModel,
        parts: Sequence[str],
        origin: str,
        key_prefix: str | None = None,
    ) -> list[tuple[str, Proposal]]:
        title = await self.title(build)
        aram = build.mode == "aram"
        if aram and "spells" in parts and NOT_IN_ARAM & set(build.spells):
            log.info("builds.aram_spells_invalid", champion_id=build.champion_id)
            parts = [p for p in parts if p != "spells"]
        params: dict[str, dict[str, Any]] = {
            "runes": {"runes": build.runes.model_dump(), "title": title},
            "spells": {
                "spells": build.spells,
                "flash_on": self.ctx.settings.features.spells_opts.flash_on,
            },
            "items": {
                "champion_id": build.champion_id,
                "position": build.position or build.mode,
                "title": title,
                "items": build.items.model_dump(),
                "map_id": HOWLING_ABYSS if aram else SUMMONERS_RIFT,
            },
        }
        out: list[tuple[str, Proposal]] = []
        for part in parts:
            key = f"{key_prefix}:{part}" if key_prefix else None
            out.append(
                (part, Proposal(PART_KIND[part], origin, params[part], key))  # type: ignore[arg-type]
            )
        return out


def current_champion(cs: dict[str, Any]) -> int:
    """Campeao travado ou, antes disso, o hover da action de pick."""
    if cs.get("my_champion_id"):
        return int(cs["my_champion_id"])
    action = cs.get("my_action") or {}
    return int(action.get("champion_id") or 0) if action.get("type") == "pick" else 0


class AutoImport:
    def __init__(
        self,
        ctx: Context,
        registry: Registry,
        pipeline: ActionPipeline,
        builds: Builds,
        tasks: TaskSet,
        position_of: Callable[[dict[str, Any]], str | None] | None = None,
    ) -> None:
        self.ctx = ctx
        self.registry = registry
        self.pipeline = pipeline
        self.builds = builds
        self.tasks = tasks
        self.position_of = position_of or (lambda cs: cs.get("my_position"))
        self._champion = 0
        self._position: str | None = None
        self._mode = "rift"
        self._fetch: asyncio.Task[BuildModel | None] | None = None
        # Ultimo (campeao, rota) pedido por champ select e geracao do import em curso: voltar a
        # uma rota ou campeao anterior reaplica, o mesmo de novo nao, e um import superado para.
        self._applied: dict[str, tuple[int, str | None]] = {}
        self._gen = 0
        self._pending: str | None = None  # champ select com import em curso (nao escreveu tudo)

    def on_champ_select(self, cs: dict[str, Any] | None) -> None:
        if cs is None:
            if self._champion:
                self._champion = 0
                self._position = None
                self._gen += 1  # import em curso para: a champ select acabou
                if self._pending is not None:  # interrompido: se a sessao voltar, importa de novo
                    self._applied.pop(self._pending, None)
                    self._pending = None
                self.tasks.spawn(
                    self.ctx.state.set_slice("builds", {"current": None, "status": "idle"}),
                    "builds_idle",
                )
            return
        mode = effective(cs.get("mode"))
        if mode not in BUILD_MODES:
            return  # Arena e modo desconhecido: sem build de Rift nem de ARAM (AJ-25)
        champion = current_champion(cs)
        position = self.position_of(cs) if mode == "rift" else None
        if champion and (champion, position, mode) != (self._champion, self._position, self._mode):
            self._champion, self._position, self._mode = champion, position, mode
            self._fetch = self.tasks.spawn(self._load(champion, position, mode), "builds_fetch")
        key = str(cs.get("id"))
        if cs.get("locked") and champion and self._applied.get(key) != (champion, position):
            self._applied[key] = (champion, position)
            self._gen += 1
            if self.registry.active_in("auto_import", mode):
                self._pending = key
                self.tasks.spawn(
                    self._import(cs, champion, position, self._gen, mode), "auto_import"
                )

    def _current(self, champion: int, position: str | None, mode: str = "rift") -> bool:
        return (self._champion, self._position, self._mode) == (champion, position, mode)

    async def _load(
        self, champion: int, position: str | None, mode: str = "rift"
    ) -> BuildModel | None:
        await self.ctx.state.set_slice("builds", {"current": None, "status": "loading"})
        try:
            build = await self.builds.get(champion, position, mode=mode)
        except ProviderUnavailable as e:
            log.info("builds.unavailable", champion_id=champion, error=str(e))
            if self._current(champion, position, mode):
                await self.ctx.state.set_slice("builds", {"current": None, "status": "error"})
            return None
        if self._current(champion, position, mode):
            value = {"current": build.model_dump(mode="json"), "status": "ready"}
            await self.ctx.state.set_slice("builds", value)
        return build

    async def _import(
        self, cs: dict[str, Any], champion: int, position: str | None, gen: int, mode: str = "rift"
    ) -> None:
        fetch = self._fetch
        build = await fetch if fetch is not None else None
        stale = build is None or build.champion_id != champion or build.mode != mode
        if build is not None and position is not None and build.position != position:
            stale = True
        if stale:
            build = await self._load(champion, position, mode)
        if build is None or gen != self._gen:
            return  # rota ou campeao mudou durante a busca: o import da mudanca aplica
        parts = [
            part
            for part in ("runes", "spells", "items")
            if self.registry.active_in(PART_KIND[part], mode)
        ]
        # A geracao entra na chave: voltar a uma rota ja aplicada nao vira `duplicate`.
        prefix = f"{cs['id']}:{champion}:{position}:{gen}"
        for _, p in await self.builds.proposals(build, parts, "feature", prefix):
            if gen != self._gen:
                return  # troca de rota no meio: nao escreve parte da rota antiga
            with contextlib.suppress(ActionRejectedError):  # ja auditado e publicado
                await self.pipeline.submit(p)
        if gen == self._gen:
            self._pending = None
