# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Matchup na champ select (spec 05): oponente provavel da minha rota, runas e arsenal com WR.

Escuta a fatia `champ_select`, recalcula com debounce quando a assinatura muda, publica a fatia
`matchup` e busca o confronto so quando `(meu campeao, oponente, rota)` muda. Aplicar runas ou
item set e sempre clique do usuario (ADR-M09), pelo pipeline Proposal -> Validator -> Executor.

Minha rota (AJ-08): em fila com rota atribuida (`ASSIGNED_QUEUES`) a `assignedPosition` vence a
escolhida no painel (`POST /v1/matchup/pin` com `position`), que fica registrada e aparece como
`manual_ignored`; nas demais (custom, blind, sem fila) a manual vence, porque la a LCU poe a
preferencia do lobby em `assignedPosition`. Sem nenhuma (blind, Practice Tool), a rota principal
do meu campeao pelos priors (`position_source: "inferred"`).

Fora de Summoner's Rift (AJ-25, `core/modes.py`) nao ha rota: nada de rota atribuida, manual
ou inferida, `position_of` devolve None e a fatia fica `unsupported_queue` com o `mode`.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Callable, Sequence
from typing import Any

import structlog

from draftsage.builds.matchup_chain import MatchupChain
from draftsage.builds.matchup_models import MatchupData
from draftsage.builds.models import POSITIONS, Position
from draftsage.builds.provider import ProviderError, ProviderUnavailable
from draftsage.core.modes import effective
from draftsage.core.supervisor import Context
from draftsage.features.actions import ActionPipeline, Proposal
from draftsage.features.auto_import import Builds, current_champion
from draftsage.features.item_sets import build_matchup_item_set
from draftsage.features.registry import Registry
from draftsage.features.tasks import TaskSet
from draftsage.matchup.lane_priors import LanePriors
from draftsage.matchup.role import (
    SMITE,
    assign,
    lane_distribution,
    main_position,
    with_hover,
    with_smite,
)

log = structlog.stdlib.get_logger(__name__)

IDLE: dict[str, Any] = {"status": "idle"}
PART_KIND = {"runes": "runes", "items": "item_sets"}
REQUEST_BUDGET = 6  # requisicoes de matchup por champ select, contando prefetch (RNF-M02)
# Filas em que a LCU atribui a rota; nelas a rota manual do painel nao vale (AJ-08).
ASSIGNED_QUEUES = frozenset({"ranked_solo_duo", "ranked_flex", "normal_draft", "quickplay"})


class MatchupError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def known_enemies(cs: dict[str, Any]) -> list[tuple[int, str, list[int]]]:
    """(campeao, picked|hover, feiticos) dos inimigos com campeao visivel."""
    out: list[tuple[int, str, list[int]]] = []
    for e in cs.get("enemies") or []:
        if e.get("champion_id"):
            out.append((int(e["champion_id"]), "picked", list(e.get("spell_ids") or [])))
        elif e.get("pick_intent_id"):
            out.append((int(e["pick_intent_id"]), "hover", list(e.get("spell_ids") or [])))
    return out[:5]


class MatchupFeature:
    def __init__(
        self,
        ctx: Context,
        registry: Registry,
        pipeline: ActionPipeline,
        builds: Builds,
        chain: MatchupChain | None,
        priors: LanePriors | None,
        tasks: TaskSet,
    ) -> None:
        self.ctx = ctx
        self.registry = registry
        self.pipeline = pipeline
        self.builds = builds
        self.chain = chain
        self.priors = priors
        self.tasks = tasks
        self.fetches = 0  # chamadas a chain.get pela fatia (sem contar prefetch)
        # Avisados quando a rota manual muda (AJ-06): sugestoes e import recalculam.
        self.position_listeners: list[Callable[[dict[str, Any]], None]] = []
        self._reset()

    def _reset(self) -> None:
        self._cs_id: str | None = None
        self._sig: tuple[Any, ...] | None = None
        self._debounce: asyncio.Task[None] | None = None
        self._pin: int | None = None
        self._position: Position | None = None
        self._fetch_key: tuple[int, int, Position] | None = None
        self._fetch: asyncio.Task[None] | None = None
        self._result: tuple[tuple[int, int, Position], MatchupData | None, str | None] | None = None
        self._prefetched: set[tuple[int, int, Position]] = set()
        self._requests_at_start = self.chain.requests if self.chain else 0

    @property
    def s(self) -> Any:
        return self.ctx.settings.matchup

    # Eventos ---------------------------------------------------------------------------------

    def on_champ_select(self, cs: dict[str, Any] | None) -> None:
        if cs is None or not self.registry.active("matchup"):
            if self._cs_id is not None or self.ctx.state.snapshot.matchup != IDLE:
                self._cancel()
                self._reset()
                self.tasks.spawn(self.ctx.state.set_slice("matchup", IDLE), "matchup_idle")
            return
        if str(cs.get("id")) != self._cs_id:
            self._cancel()
            self._reset()
            self._cs_id = str(cs.get("id"))
        sig = self._signature(cs)
        if sig == self._sig:
            return
        self._sig = sig
        if self._debounce is not None:
            self._debounce.cancel()
        self._debounce = self.tasks.spawn(self._debounced(), "matchup_debounce")

    def _signature(self, cs: dict[str, Any]) -> tuple[Any, ...]:
        spells = self.s.use_enemy_spells
        enemies = tuple((c, st, tuple(sp) if spells else ()) for c, st, sp in known_enemies(cs))
        return (
            cs.get("id"),
            cs.get("queue_kind"),
            cs.get("mode"),
            cs.get("my_position"),
            current_champion(cs),
            enemies,
            self._pin,
            self._position,
        )

    async def _debounced(self) -> None:
        await self.ctx.clock.sleep(self.s.debounce_ms / 1000)
        await self.recompute()

    def _cancel(self) -> None:
        for t in (self._debounce, self._fetch):
            if t is not None:
                t.cancel()

    # Pin e rota manual -----------------------------------------------------------------------

    async def pin(
        self, champion_id: int | None, position: Position | None, set_position: bool
    ) -> dict[str, Any]:
        if not self.registry.active("matchup"):
            raise MatchupError(409, "feature_disabled", "Funcao matchup desligada.")
        if self.ctx.state.snapshot.connection.state != "connected":
            raise MatchupError(409, "lcu_disconnected", "Client do League nao conectado.")
        cs = self.ctx.state.snapshot.champ_select
        if not cs:
            raise MatchupError(409, "not_in_champ_select", "Fora da selecao de campeoes.")
        if champion_id is not None and champion_id not in {c for c, _, _ in known_enemies(cs)}:
            raise MatchupError(422, "validation_error", "Campeao fora dos inimigos conhecidos.")
        if str(cs.get("id")) != self._cs_id:
            self._reset()
            self._cs_id = str(cs.get("id"))
        self._pin = champion_id
        if set_position:
            self._position = position
        if self._debounce is not None:
            self._debounce.cancel()
        self._sig = self._signature(cs)
        if set_position:
            for listener in self.position_listeners:
                listener(cs)
        await self.recompute()
        return self.ctx.state.snapshot.matchup

    # Calculo -----------------------------------------------------------------------------------

    async def recompute(self) -> None:
        cs = self.ctx.state.snapshot.champ_select
        if cs is None or not self.registry.active("matchup"):
            return
        sig = self._signature(cs)
        value = await self._compute(cs)
        now = self.ctx.state.snapshot.champ_select
        if now is None or self._signature(now) != sig:
            return  # sessao ou pin mudou durante o calculo; o recalculo da mudanca publica
        await self.ctx.state.set_slice("matchup", value)

    async def _compute(self, cs: dict[str, Any]) -> dict[str, Any]:
        me = current_champion(cs)
        pin = None
        if self._pin is not None or self._position is not None:
            pin = {"champion_id": self._pin, "position": self._position}
        v: dict[str, Any] = {
            "status": "idle",
            "champ_select_id": cs.get("id"),
            "my_position": None,
            "position_source": None,
            "manual_ignored": False,
            "my_champion_id": me or None,
            "opponents": [],
            "p_unknown": None,
            "primary_opponent": None,
            "pin": pin,
            "scope": None,
            "source": None,
            "patch": None,
            "tier": None,
            "summary": None,
            "low_sample": False,
            "runes_options": [],
            "arsenal": None,
            "fetched_at": None,
            "error": None,
            "mode": effective(cs.get("mode")),
        }
        if v["mode"] != "rift" or not self.registry.active_in("matchup", v["mode"]):
            return v | {"status": "unsupported_queue"}
        enemies = known_enemies(cs)
        patch = await self._patch()
        priors: dict[int, dict[str, float]] = {}
        if self.priors is not None and patch is not None:
            priors = await self.priors.get(patch, [me] + [c for c, _, _ in enemies])

        position, source = self._my_position(cs, priors.get(me))
        manual = self._manual(cs)
        ignored = source == "assigned" and manual is not None and manual != position
        v |= {"my_position": position, "position_source": source, "manual_ignored": ignored}
        if position is None:
            opponents = [{"champion_id": c, "state": st, "p_lane": None} for c, st, _ in enemies]
            return v | {"status": "no_position", "opponents": opponents}
        if not enemies:
            return v | {"status": "waiting_enemies"}

        dists = []
        for c, st, spells in enemies:
            d = lane_distribution(priors.get(c), self.s.eps)
            if st == "hover":
                d = with_hover(d, self.s.hover_weight)
            if self.s.use_enemy_spells and SMITE in spells:
                d = with_smite(d)
            dists.append(d)
        p_lane = [round(p[position], 4) for p in assign(dists)]
        ranked = sorted(
            ((c, st, p) for (c, st, _), p in zip(enemies, p_lane, strict=True)),
            key=lambda o: -o[2],
        )
        p_unknown = round(max(0.0, 1 - sum(p_lane)), 4)
        v["opponents"] = [{"champion_id": c, "state": st, "p_lane": p} for c, st, p in ranked]
        v["p_unknown"] = p_unknown

        pinned = next((o for o in ranked if o[0] == self._pin), None)
        if pinned is not None:
            vs, p_vs = pinned[0], pinned[2]
        elif ranked[0][2] >= max(p_unknown, self.s.confidence_min):
            vs, p_vs = ranked[0][0], ranked[0][2]
        else:
            return v | {"status": "uncertain"}
        v["primary_opponent"] = {"champion_id": vs, "p_lane": p_vs, "pinned": pinned is not None}
        if not me:
            return v | {"status": "waiting_champion"}
        if self.chain is None or patch is None:
            return v | {"status": "error", "error": "Fontes de matchup indisponiveis."}

        key = (me, vs, position)
        tier = self.ctx.settings.builds.tier
        if self._result is not None and self._result[0] == key:
            data, error = self._result[1], self._result[2]
            if data is None:
                return v | {"status": "error", "error": error}
            return v | self._data_fields(data)
        if self._fetch_key != key:
            if self._fetch is not None:
                self._fetch.cancel()
            self._fetch_key = key
            self.fetches += 1
            self._fetch = self.tasks.spawn(
                self._load(self.chain, key, tier, patch), "matchup_fetch"
            )
        second = next((o for o in ranked if o[0] != vs), None)
        if second is not None and second[2] >= self.s.prefetch_min_p:
            self._prefetch((me, second[0], position), tier, patch)
        return v | {"status": "loading"}

    def position_of(self, cs: dict[str, Any]) -> Position | None:
        """Rota efetiva sem inferencia (sugestoes de pick/ban); None fora do Rift (AJ-25)."""
        if effective(cs.get("mode")) != "rift":
            return None
        return self._chosen_position(cs)[0]

    def _manual(self, cs: dict[str, Any]) -> Position | None:
        return self._position if str(cs.get("id")) == self._cs_id else None

    def _chosen_position(self, cs: dict[str, Any]) -> tuple[Position | None, str | None]:
        # Em sala custom o `assignedPosition` e so a preferencia do lobby (verificado ao vivo em
        # 2026-12-22): la a manual vence. Em fila com rota atribuida, a da LCU vence (AJ-08).
        assigned = cs.get("my_position")
        if assigned in POSITIONS and cs.get("queue_kind") in ASSIGNED_QUEUES:
            return assigned, "assigned"
        manual = self._manual(cs)
        if manual is not None:
            return manual, "manual"
        if assigned in POSITIONS:
            return assigned, "assigned"
        return None, None

    def _my_position(
        self, cs: dict[str, Any], my_prior: dict[str, float] | None
    ) -> tuple[Position | None, str | None]:
        position, source = self._chosen_position(cs)
        if position is not None:
            return position, source
        inferred = main_position(my_prior)
        return (inferred, "inferred") if inferred else (None, None)

    def _data_fields(self, data: MatchupData) -> dict[str, Any]:
        d = data.model_dump(mode="json")
        return {
            "status": "ready",
            "scope": d["scope"],
            "source": d["source"],
            "patch": d["patch"],
            "tier": d["tier"],
            "summary": d["summary"],
            "low_sample": d["low_sample"],
            "runes_options": d["runes_options"],
            "arsenal": d["arsenal"],
            "fetched_at": d["fetched_at"],
        }

    async def _patch(self) -> str | None:
        # Patch da LCU primeiro: `Builds._patches` consulta o versions.json da DDragon.
        if self.ctx.state.snapshot.connection.patch:
            return self.ctx.state.snapshot.connection.patch
        try:
            patch, _ = await self.builds._patches()
        except ProviderUnavailable:
            return None
        return patch

    async def _load(
        self, chain: MatchupChain, key: tuple[int, int, Position], tier: str, patch: str
    ) -> None:
        me, vs, position = key
        data: MatchupData | None = None
        error: str | None = None
        try:
            data = await chain.get(me, position, vs, tier, patch)
        except ProviderUnavailable as e:
            log.info("matchup.unavailable", champion_id=me, vs=vs, error=str(e))
            error = "Nenhuma fonte tem dados deste confronto."
        if self._fetch_key != key:
            return  # oponente ou campeao mudou durante a busca (CA-M09)
        self._result = (key, data, error)
        await self.recompute()

    def _prefetch(self, key: tuple[int, int, Position], tier: str, patch: str) -> None:
        chain = self.chain
        used = chain.requests - self._requests_at_start if chain else REQUEST_BUDGET
        if chain is None or key in self._prefetched or used >= REQUEST_BUDGET - 2:
            return
        self._prefetched.add(key)
        me, vs, position = key

        async def warm() -> None:
            with contextlib.suppress(ProviderUnavailable):
                await chain.get(me, position, vs, tier, patch)

        self.tasks.spawn(warm(), "matchup_prefetch")

    # Aplicar -----------------------------------------------------------------------------------

    async def get(
        self, champion_id: int, vs: int, position: Position, tier: str | None = None
    ) -> MatchupData:
        if self.chain is None:
            raise ProviderUnavailable("fontes de matchup nao configuradas")
        patch = await self._patch()
        if patch is None:
            raise ProviderUnavailable("patch atual desconhecido")
        return await self.chain.get(
            champion_id, position, vs, tier or self.ctx.settings.builds.tier, patch
        )

    async def proposals(
        self,
        data: MatchupData,
        parts: Sequence[str],
        rune_option_id: str | None,
    ) -> list[tuple[str, Proposal]]:
        """Propostas de origem `user`. Sem chave de idempotencia: o ultimo clique vence."""
        title = await self._title(data)
        out: list[tuple[str, Proposal]] = []
        for part in parts:
            if part == "runes":
                option = next((r for r in data.runes_options if r.id == rune_option_id), None)
                if option is None:
                    raise MatchupError(
                        404, "not_found", "Opcao de runas inexistente no dado atual."
                    )
                runes = {
                    "primary_style_id": option.primary_style_id,
                    "sub_style_id": option.sub_style_id,
                    "perk_ids": option.perk_ids,
                }
                out.append((part, Proposal("runes", "user", {"runes": runes, "title": title})))
            elif part == "items":
                if data.arsenal is None:
                    raise MatchupError(404, "not_found", "Sem arsenal para este confronto.")
                item_set = build_matchup_item_set(
                    data.champion_id,
                    data.position,
                    data.vs_champion_id,
                    title,
                    data.arsenal.model_dump(mode="json"),
                )
                params = {
                    "champion_id": data.champion_id,
                    "position": data.position,
                    "title": title,
                    "item_set": item_set,
                }
                out.append((part, Proposal("item_sets", "user", params)))
        return out

    async def _title(self, data: MatchupData) -> str:
        names = [str(data.champion_id), str(data.vs_champion_id)]
        if self.builds.static is not None:
            with contextlib.suppress(ProviderError):
                static = await self.builds.static.load(data.patch)
                names = [
                    static.champion(data.champion_id).name,
                    static.champion(data.vs_champion_id).name,
                ]
        return f"{names[0]} vs {names[1]}"
