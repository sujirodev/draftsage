# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Sugestoes de pick/ban (RF-16) pelo Ranker (padrao: features/advisor_feature).

Pick: os candidatos (pickable) passam pelo filtro de rota antes do ranqueador, pela
distribuicao de rotas do patch (`LanePriors.table`, a mesma do matchup); campeao abaixo de
`matchup.lane_min_p` na minha rota fica de fora. Sem a tabela, nao filtra. A rota efetiva
(`position_of`, a do matchup) vai ao ranqueador em `champ_select["my_position"]`.

Troca de rota (AJ-06) entra na assinatura e recalcula; resposta pedida com a rota ou a acao
antiga (o advisor pode demorar) e descartada sem publicar.

Sem pisca (AJ-04): depois de uma resposta do advisor para a mesma sessao, rota e acao, a lista
dele fica publicada com `stale: true` durante o recalculo e quando o recalculo cai no ranqueador
(so os campeoes ainda disponiveis). Outra acao, rota ou sessao nao reaproveita a lista. Um
recalculo que termina depois de outro mais novo ja publicado e descartado (revisao do lote 1).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import structlog

from draftsage.core.events import SuggestionUpdated
from draftsage.core.supervisor import Context
from draftsage.features.base import Ranker
from draftsage.features.pick_ban_auto import LIST_URI
from draftsage.features.registry import Registry
from draftsage.features.tasks import TaskSet
from draftsage.lcu.gateway import LcuGateway
from draftsage.matchup.lane_priors import LanePriors

log = structlog.stdlib.get_logger(__name__)


def _signature(cs: dict[str, Any], position: str | None) -> tuple[Any, ...]:
    action = cs.get("my_action") or {}
    return (
        cs.get("id"),
        position,
        action.get("id"),
        action.get("type"),
        tuple(cs.get("ally_champion_ids") or []),
        tuple(cs.get("ally_pick_intent_ids") or []),
        tuple(cs.get("enemy_champion_ids") or []),
        tuple(cs.get("banned_champion_ids") or []),
        # Modo e parceiros do trio da Arena (AJ-25): hover ou lock do parceiro recalcula.
        cs.get("mode"),
        tuple((p.get("champion_id"), p.get("pick_intent_id")) for p in cs.get("partners") or []),
    )


def _taken(cs: dict[str, Any]) -> set[int]:
    """Campeoes que nao podem ser sugeridos: a lista de pickable da LCU nao tira banidos nem
    escolhidos (visto nos cenarios 02 e 03 da validacao do lote 1)."""
    keys = (
        "ally_champion_ids",
        "ally_pick_intent_ids",
        "enemy_champion_ids",
        "banned_champion_ids",
    )
    return {int(c) for k in keys for c in cs.get(k) or [] if c and int(c) > 0}


def _request(cs: dict[str, Any], position: str | None) -> tuple[Any, ...]:
    """O que torna uma resposta valida: mesma sessao, rota e acao (id e tipo)."""
    action = cs.get("my_action") or {}
    return (cs.get("id"), position, action.get("id"), action.get("type"))


class PickBanSuggest:
    def __init__(
        self,
        ctx: Context,
        registry: Registry,
        gateway: LcuGateway,
        tasks: TaskSet,
        ranker: Ranker | None = None,
        priors: LanePriors | None = None,
        position_of: Callable[[dict[str, Any]], str | None] | None = None,
    ) -> None:
        self.ctx = ctx
        self.registry = registry
        self.gateway = gateway
        self.tasks = tasks
        self.ranker = ranker
        self.priors = priors
        self.position_of = position_of or (lambda cs: cs.get("my_position"))
        self._sig: tuple[Any, ...] | None = None
        self._advisor: tuple[tuple[Any, ...], dict[str, Any]] | None = None
        self._seq = 0  # ordem dos recalculos
        self._done = 0  # recalculo mais novo ja publicado

    def on_champ_select(self, cs: dict[str, Any] | None) -> None:
        if cs is None:
            if self._sig is not None:
                self._sig = None
                self._advisor = None
                self.tasks.spawn(self._publish(None), "suggest_clear")
            return
        sig = _signature(cs, self.position_of(cs))
        if sig != self._sig and self.registry.active_in("pick_ban_suggest", cs.get("mode")):
            self._sig = sig
            self.tasks.spawn(self.refresh(), "suggest")

    async def refresh(self) -> dict[str, Any] | None:
        self._seq += 1
        seq = self._seq
        cs = self.ctx.state.snapshot.champ_select
        action = (cs or {}).get("my_action")
        if not cs or not action or action.get("type") not in ("pick", "ban"):
            await self._publish(None)
            return None
        items: list[dict[str, Any]] = []
        stale = False
        fresh: tuple[Any, ...] | None = None
        if self.ranker is not None and self.registry.active_in("pick_ban_suggest", cs.get("mode")):
            position = self.position_of(cs)
            key = _request(cs, position)
            taken = _taken(cs)
            kept = self._advisor[1] if self._advisor and self._advisor[0] == key else None
            if kept is not None:
                left = [i for i in kept["items"] if i["champion_id"] not in taken]
                await self._publish(kept | {"items": left, "stale": True})
            r = await self.gateway.get(LIST_URI[action["type"]])
            pool = [int(c) for c in r.body] if r.ok and isinstance(r.body, list) else []
            pool = [c for c in pool if c not in taken]
            if action["type"] == "pick" and position:
                pool = await self._in_lane(pool, position)
            view = cs | {"my_position": position}
            ranked = await self.ranker.suggest(view, action["type"], pool, limit=3)
            now = self.ctx.state.snapshot.champ_select
            if not now or _request(now, self.position_of(now)) != _request(cs, position):
                log.info("suggest.stale", position=position, action_id=action.get("id"))
                return None
            items = [s.model_dump() for s in ranked if s.champion_id in pool][:3]
            if any(i["source"] == "advisor" for i in items):
                fresh = key
            else:
                # A lista do advisor de agora: outro recalculo pode ter respondido no meio.
                last = self._advisor[1] if self._advisor and self._advisor[0] == key else None
                old = [i for i in (last or {}).get("items", []) if i["champion_id"] in pool]
                if old:
                    items, stale = old, True
        value: dict[str, Any] = {
            "for_action_id": action["id"],
            "action_type": action["type"],
            "champ_select_id": cs["id"],
            "items": items,
        }
        if seq < self._done:
            log.info("suggest.superseded", action_id=action.get("id"))
            return None
        self._done = seq
        if stale:
            value["stale"] = True
        elif fresh is not None:
            self._advisor = (fresh, value)
        await self._publish(value)
        return value

    async def _in_lane(self, pool: list[int], position: str) -> list[int]:
        patch = self.ctx.state.snapshot.connection.patch
        if self.priors is None or not patch:
            return pool
        table = await self.priors.table(patch)
        if not table:
            return pool
        min_p = self.ctx.settings.matchup.lane_min_p
        return [c for c in pool if table.get(c, {}).get(position, 0.0) >= min_p]

    async def _publish(self, value: dict[str, Any] | None) -> None:
        if await self.ctx.state.set_slice("suggestions", value) is not None:
            await self.ctx.bus.publish(SuggestionUpdated(suggestions=value))
