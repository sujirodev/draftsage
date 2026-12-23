# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Liga o ranqueador (rules/) e o advisor (llm/) as features (RF-16, RF-26 a RF-28).

`AdvisorFeature` implementa o `Ranker` usado por `pick_ban_suggest`: com a feature `advisor`
ativa e chave configurada, o Claude refina a lista; em qualquer outro caso (ou falha), vale o
ranqueador deterministico. Pool do usuario pela maestria da LCU (leitura, uma vez por sessao).

`llm.advisor` (SDK anthropic, ~4 s para importar) so e carregado quando ha chave, fora do loop.

Por modo (AJ-25): no Rift, estatisticas da rota; no ARAM, sem rota (pool e composicao); na
Arena, bans pela maior taxa de top 3 e picks pela dupla (`rules/arena.py`, dados de
`builds/arena.ArenaData`). O modo e os parceiros do trio vao no contexto do advisor.
"""

from __future__ import annotations

import asyncio
import importlib
from collections.abc import Callable, Sequence
from datetime import datetime
from typing import TYPE_CHECKING, Any

import structlog

from draftsage.builds.arena import ArenaData, ArenaDuo, ArenaTierRow
from draftsage.builds.provider import ProviderUnavailable
from draftsage.config.secrets import get_anthropic_key
from draftsage.config.settings import AdvisorSettings
from draftsage.core.modes import effective
from draftsage.core.supervisor import Context
from draftsage.features.base import ActionType, Suggestion
from draftsage.features.registry import Registry
from draftsage.lcu.gateway import LcuGateway, LcuNotConnected
from draftsage.lcu.http import LcuUnavailable
from draftsage.llm import claude_cli
from draftsage.llm.schemas import AdvisorContext, AdvisorResult
from draftsage.llm.spend import SpendTracker
from draftsage.matchup.lane_priors import LanePriors
from draftsage.rules import arena as arena_rules
from draftsage.rules.champion_pool import ChampionPool, pool_from_mastery
from draftsage.rules.ranker import MAX_SUGGESTIONS, ChampionStat, Ranked, RankInput, rank
from draftsage.storage.db import Database

if TYPE_CHECKING:
    from draftsage.llm.advisor import Advisor, AdvisorClient

log = structlog.stdlib.get_logger(__name__)

MASTERY_URI = "/lol-champion-mastery/v1/local-player/champion-mastery"
ClientFactory = Callable[[str, AdvisorSettings], "AdvisorClient"]


class AdvisorUnavailable(Exception):
    """Advisor desligado ou sem chave (API: 503 advisor_unavailable)."""


def effective_backend(setting: str, has_key: bool, has_cli: bool) -> str | None:
    """auto = api com chave, senao claude_cli com o CLI; None = nenhum disponivel."""
    if setting == "api":
        return "api" if has_key else None
    if setting == "claude_cli":
        return "claude_cli" if has_cli else None
    if has_key:
        return "api"
    return "claude_cli" if has_cli else None


class NoChampSelect(Exception):
    """Sem action de pick/ban do jogador local (API: 409 not_my_turn)."""


def _ids(values: Any) -> tuple[int, ...]:
    return tuple(int(v) for v in values or () if isinstance(v, int) and v > 0)


def partner_champions(cs: dict[str, Any]) -> tuple[int, ...]:
    """Arena: campeao travado ou, antes, o intent de cada parceiro do trio."""
    out: list[int] = []
    for p in cs.get("partners") or []:
        cid = p.get("champion_id") or p.get("pick_intent_id") or 0
        if isinstance(cid, int) and cid > 0:
            out.append(cid)
    return tuple(out)


def time_left_ms(cs: dict[str, Any], now: datetime) -> int | None:
    timer = cs.get("timer") or {}
    left = timer.get("adjusted_time_left_ms")
    received = timer.get("received_at")
    if not isinstance(left, int) or not isinstance(received, str):
        return None
    elapsed = (now - datetime.fromisoformat(received.replace("Z", "+00:00"))).total_seconds()
    return max(0, left - int(elapsed * 1000))


class AdvisorFeature:
    def __init__(
        self,
        ctx: Context,
        registry: Registry,
        gateway: LcuGateway,
        db: Database | None,
        client_factory: ClientFactory | None = None,
        priors: LanePriors | None = None,
        arena: ArenaData | None = None,
    ) -> None:
        self.ctx = ctx
        self.priors = priors
        self.arena = arena
        self.registry = registry
        self.gateway = gateway
        self.db = db
        self.client_factory = client_factory
        self.advisor: Advisor | None = None
        self.backend: str | None = None
        self.cli_path: str | None = None
        self._pool: ChampionPool | None = None
        self._pool_cs: str | None = None
        self._configured = False  # AJ-17: antes da 1a configuracao a fatia diz "starting"

    # Chave e estado -------------------------------------------------------------------------

    async def configure(self) -> None:
        """Le a chave e o CLI, escolhe o backend, recria o advisor e publica a fatia `advisor`.

        Sem estado intermediario (AJ-17): ate a primeira configuracao a fatia diz `starting`; numa
        reconfiguracao o advisor anterior segue publicado ate o novo ficar pronto.
        """
        if not self._configured:
            await self.publish_state()
        cfg = self.ctx.settings.advisor
        key = await asyncio.to_thread(get_anthropic_key)
        self.cli_path = await asyncio.to_thread(claude_cli.find_claude_cli, cfg.cli_path)
        self.backend = effective_backend(cfg.backend, bool(key), self.cli_path is not None)
        advisor: Advisor | None = None
        if self.backend is not None and self.db is not None:
            mod = await asyncio.to_thread(importlib.import_module, "draftsage.llm.advisor")
            spend = SpendTracker(self.db, self.ctx.clock, cfg.daily_cap_usd)
            if self.backend == "api" and key:
                factory = self.client_factory or mod.AnthropicAdvisorClient.from_settings
                advisor = mod.Advisor(factory(key, cfg), spend, cfg)
            elif self.cli_path is not None:
                client = claude_cli.ClaudeCliAdvisorClient([self.cli_path], cfg.cli_model)
                advisor = mod.Advisor(client, spend, cfg, model=f"claude-cli:{cfg.cli_model}")
        self.advisor = advisor
        self._configured = True
        self.registry.key_status = "configured" if key else "missing"
        self.registry.advisor_available = self.backend is not None
        await self.registry.publish()
        await self.publish_state()

    async def check_model(self) -> None:
        if self.advisor is not None and self.registry.active("advisor"):
            await self.advisor.check_model()
            await self.publish_state()

    def active(self) -> bool:
        return self.advisor is not None and self.registry.active("advisor")

    async def publish_state(self) -> None:
        cfg = self.ctx.settings.advisor
        extra: dict[str, Any] = {
            "key": self.registry.key_status,
            "backend": self.backend,
            "backend_setting": cfg.backend,
            "cli_available": self.cli_path is not None,
            "cli_model": cfg.cli_model,
        }
        if self.advisor is None and not self._configured and self.registry.active("advisor"):
            value: dict[str, Any] = {"status": "starting", **extra}
        elif self.advisor is None or not self.registry.active("advisor"):
            value = {"status": "disabled", **extra}
        else:
            value = {**await self.advisor.state(), **extra}
        await self.ctx.state.set_slice("advisor", value)

    async def probe(self) -> AdvisorResult:
        """Chamada minima (botao Testar). Levanta AdvisorUnavailable sem backend."""
        if self.advisor is None:
            raise AdvisorUnavailable
        try:
            return await self.advisor.probe()
        finally:
            await self.publish_state()

    # Ranker (pick_ban_suggest) --------------------------------------------------------------

    async def _user_pool(self, cs_id: str) -> ChampionPool:
        if self._pool is not None and self._pool_cs == cs_id:
            return self._pool
        pool = ChampionPool()
        try:
            r = await self.gateway.get(MASTERY_URI)
            if r.ok and isinstance(r.body, list):
                pool = pool_from_mastery(r.body)
        except (LcuNotConnected, LcuUnavailable) as e:
            log.info("advisor.mastery_unavailable", error=type(e).__name__)
        self._pool, self._pool_cs = pool, cs_id
        return pool

    async def _lane_stats(self, position: Any) -> list[ChampionStat]:
        """Campeoes da minha rota no patch (OP.GG lane meta), acima de `lane_min_p`."""
        patch = self.ctx.state.snapshot.connection.patch
        if self.priors is None or not patch or not isinstance(position, str):
            return []
        min_p = self.ctx.settings.matchup.lane_min_p
        return [
            ChampionStat(
                champion_id=s["champion_id"],
                games=s["games"],
                win_rate=s["win_rate"],
                pick_rate=s["pick_rate"],
            )
            for s in await self.priors.lane_stats(patch, position)
            if s["role_rate"] >= min_p
        ]

    async def _arena_duos(self, champion_id: int) -> list[ArenaDuo]:
        patch = self.ctx.state.snapshot.connection.patch
        if self.arena is None or not patch:
            return []
        try:
            data = await self.arena.champion(champion_id, patch, self.ctx.settings.builds.tier)
        except ProviderUnavailable:
            return []
        return data.duos

    async def _arena_ranked(
        self,
        cs: dict[str, Any],
        action_type: ActionType,
        inp: RankInput,
        partners: tuple[int, ...],
    ) -> tuple[Ranked, ...]:
        """Bans pela taxa de top 3 (sem as boas duplas do trio) e picks pela dupla."""
        patch = self.ctx.state.snapshot.connection.patch
        rows: list[ArenaTierRow] = []
        if self.arena is not None and patch:
            try:
                rows = await self.arena.tier_list(patch)
            except ProviderUnavailable:
                rows = []
        if action_type == "ban":
            # Na vez de ban o campeao da acao e o alvo do ban: so o travado e o meu campeao.
            mine = int(cs.get("my_champion_id") or 0)
            trio = [c for c in (mine, *partners) if c > 0]
            avoid = arena_rules.avoid_for_synergy([await self._arena_duos(c) for c in trio])
            return tuple(arena_rules.rank_bans(rows, inp.allowed_ids, inp.unavailable_ids, avoid))
        duos = await self._arena_duos(partners[0]) if partners else []
        return tuple(
            arena_rules.rank_picks(rows, inp.allowed_ids, inp.unavailable_ids, inp.pool, duos)
        )

    async def context(
        self, cs: dict[str, Any], action_type: ActionType, candidates: Sequence[int]
    ) -> AdvisorContext:
        mode = effective(cs.get("mode"))
        allies = _ids(cs.get("ally_champion_ids"))
        intents = _ids(cs.get("ally_pick_intent_ids"))
        enemies = _ids(cs.get("enemy_champion_ids"))
        banned = _ids(cs.get("banned_champion_ids"))
        partners = partner_champions(cs) if mode == "arena" else ()
        mine = cs.get("my_champion_id") or None
        position = cs.get("my_position") if mode == "rift" else None
        inp = RankInput(
            action_type=action_type,
            allowed_ids=frozenset(candidates),
            unavailable_ids=frozenset(allies + intents + enemies + banned + partners),
            stats=await self._lane_stats(position),
            enemy_ids=enemies,
            my_champion_id=mine,
            pool=await self._user_pool(str(cs.get("id"))),
        )
        ranked = None
        if mode == "arena":
            ranked = await self._arena_ranked(cs, action_type, inp, partners)
        action = cs.get("my_action") or {}
        return AdvisorContext(
            action_type=action_type,
            rank_input=inp,
            champ_select_id=str(cs.get("id") or ""),
            for_action_id=action.get("id"),
            position=position,
            ally_champion_ids=allies,
            enemy_champion_ids=enemies,
            banned_champion_ids=banned,
            time_left_ms=time_left_ms(cs, self.ctx.clock.now()),
            mode=mode,
            partner_champion_ids=partners,
            ranked=ranked,
        )

    async def suggest(
        self,
        champ_select: dict[str, Any],
        action_type: ActionType,
        candidates: Sequence[int],
        *,
        limit: int = 3,
    ) -> list[Suggestion]:
        actx = await self.context(champ_select, action_type, candidates)
        if self.advisor is not None and self.registry.active_in("advisor", actx.mode):
            result = await self.advisor.suggest(actx)
            await self.publish_state()
            items = [i.model_dump() for i in result.suggestions.items]
        else:
            ranked = list(actx.ranked) if actx.ranked is not None else rank(actx.rank_input)
            items = [r.to_item(action_type).model_dump() for r in ranked]
        return [Suggestion(**i) for i in items[: min(limit, MAX_SUGGESTIONS)]]

    # Pergunta livre (POST /v1/advisor/ask) --------------------------------------------------

    async def ask(self, question: str | None, candidates: Sequence[int]) -> AdvisorResult:
        """Levanta AdvisorUnavailable, NoChampSelect ou llm.advisor.SpendCapReached."""
        if self.advisor is None or not self.registry.active("advisor"):
            raise AdvisorUnavailable
        cs = self.ctx.state.snapshot.champ_select
        action = (cs or {}).get("my_action") or {}
        if not cs or action.get("type") not in ("pick", "ban"):
            raise NoChampSelect
        actx = await self.context(cs, action["type"], candidates)
        try:
            return await self.advisor.ask(actx, question)
        finally:
            await self.publish_state()
