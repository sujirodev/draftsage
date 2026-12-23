# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Arena (AJ-25): fatia `arena` com duplas, augments e itens, e item set da Arena ao travar.

Servico proprio (`name = "arena"`) que escuta a fatia `champ_select`. So age em modo `arena`
(`core/modes.py`). A cada mudanca do meu campeao ou do campeao (lock ou hover) dos parceiros
do trio, recalcula:

- `duos_for_me`: melhores parceiros do campeao do meu duo (o que eu deveria escolher);
- `duos_for_partner`: melhores parceiros do meu campeao (so exibido, para sugerir ao duo);
- `augments` e `items` do meu campeao, se a fonte tiver.

Ao travar, importa o item set da Arena (mapa 30) se `item_sets` e `auto_import` estiverem
ativos no modo. Runas e feiticos nunca (augments e feiticos proprios da Arena). Fonte unica
(Lolalytics): sem dados, a fatia fica `error` e o resto do daemon segue.
"""

from __future__ import annotations

import asyncio
import contextlib
from typing import Any

import structlog

from draftsage.builds.arena import ArenaChampion, ArenaData, ArenaDuo
from draftsage.builds.provider import ProviderError, ProviderUnavailable
from draftsage.builds.static_data import StaticDataLoader
from draftsage.core.events import StatePatch
from draftsage.core.modes import effective
from draftsage.core.supervisor import Context
from draftsage.features.actions import ActionPipeline, ActionRejectedError, Proposal
from draftsage.features.auto_import import current_champion
from draftsage.features.item_sets import ARENA_MAP, item_set_uid
from draftsage.features.registry import Registry
from draftsage.features.tasks import TaskSet
from draftsage.lcu.policy import ITEM_SET_PREFIX

log = structlog.stdlib.get_logger(__name__)

MAX_DUOS = 5
MIN_DUO_GAMES = 30
MAX_AUGMENTS = 6
MIN_AUGMENT_GAMES = 100


def partners_view(cs: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for p in cs.get("partners") or []:
        locked, intent = int(p.get("champion_id") or 0), int(p.get("pick_intent_id") or 0)
        state = "picked" if locked else ("hover" if intent else "none")
        cid = locked or intent or None
        out.append({"cell_id": p.get("cell_id"), "champion_id": cid, "state": state})
    return out


def _duos(duos: list[ArenaDuo], taken: set[int]) -> list[dict[str, Any]]:
    good = [d for d in duos if d.games >= MIN_DUO_GAMES and d.champion_id not in taken]
    return [d.model_dump() for d in good[:MAX_DUOS]]


def _augments(data: ArenaChampion) -> list[dict[str, Any]]:
    good = [a for a in data.augments if a.games >= MIN_AUGMENT_GAMES]
    best: dict[int, Any] = {}
    for a in sorted(good, key=lambda a: (-a.win_rate, a.augment_id)):
        best.setdefault(a.augment_id, a)
    return [a.model_dump() for a in list(best.values())[:MAX_AUGMENTS]]


def build_arena_item_set(champion_id: int, title: str, data: ArenaChampion) -> dict[str, Any]:
    labels = (
        ("start", "Inicio"),
        ("core", "Principais"),
        ("prismatic", "Prismaticos"),
        ("situational", "Situacionais"),
    )
    items = data.items.model_dump()
    blocks = [
        {"type": label, "items": [{"id": str(i), "count": 1} for i in items[key]]}
        for key, label in labels
        if items.get(key)
    ]
    return {
        "title": f"{ITEM_SET_PREFIX} {title}",
        "type": "custom",
        "map": "any",
        "mode": "any",
        "associatedChampions": [champion_id],
        "associatedMaps": [ARENA_MAP],
        "uid": item_set_uid(champion_id, "arena"),
        "sortrank": 0,
        "startedFrom": "blank",
        "preferredItemSlots": [],
        "blocks": blocks,
    }


class ArenaFeature:
    name = "arena"

    def __init__(
        self,
        ctx: Context,
        registry: Registry,
        pipeline: ActionPipeline,
        arena: ArenaData | None,
        static: StaticDataLoader | None,
        tasks: TaskSet,
    ) -> None:
        self.ctx = ctx
        self.registry = registry
        self.pipeline = pipeline
        self.arena = arena
        self.static = static
        self.tasks = tasks
        self._sig: tuple[Any, ...] | None = None
        self._imported: set[tuple[str, int]] = set()
        self._job: asyncio.Task[None] | None = None

    async def run(self, ctx: Context) -> None:
        with ctx.bus.subscribe(["state.patch"]) as sub:
            async for ev in sub:
                if isinstance(ev, StatePatch) and ev.slice == "champ_select":
                    try:
                        self.on_champ_select(ev.value)
                    except Exception:
                        log.exception("arena.dispatch_failed")

    def on_champ_select(self, cs: dict[str, Any] | None) -> None:
        if cs is None or effective(cs.get("mode")) != "arena":
            if self._sig is not None:
                self._sig = None
                if self._job is not None:
                    self._job.cancel()
                self.tasks.spawn(self.ctx.state.set_slice("arena", None), "arena_clear")
            return
        me = current_champion(cs)
        sig = (cs.get("id"), me, tuple((p["champion_id"], p["state"]) for p in partners_view(cs)))
        if sig != self._sig:
            self._sig = sig
            if self._job is not None:
                self._job.cancel()
            self._job = self.tasks.spawn(self._recompute(cs, sig), "arena_recompute")
        key = (str(cs.get("id")), me)
        wanted = all(self.registry.active_in(f, "arena") for f in ("auto_import", "item_sets"))
        if cs.get("locked") and me and key not in self._imported and wanted:
            self._imported.add(key)
            self.tasks.spawn(self._import(cs, me), "arena_import")

    async def _data(self, champion_id: int) -> ArenaChampion:
        patch = self.ctx.state.snapshot.connection.patch
        if self.arena is None or not patch:
            raise ProviderUnavailable("fonte da Arena indisponivel")
        return await self.arena.champion(champion_id, patch, self.ctx.settings.builds.tier)

    async def _recompute(self, cs: dict[str, Any], sig: tuple[Any, ...]) -> None:
        me = current_champion(cs)
        partners = partners_view(cs)
        partner = next((p["champion_id"] for p in partners if p["champion_id"]), None)
        value: dict[str, Any] = {
            "status": "loading",
            "champ_select_id": cs.get("id"),
            "my_champion_id": me or None,
            "partners": partners,
            "partner_champion_id": partner,
            "duos_for_me": [],
            "duos_for_partner": [],
            "augments": [],
            "items": None,
            "source": None,
            "patch": self.ctx.state.snapshot.connection.patch,
            "error": None,
        }
        if not me and not partner:
            await self._publish(sig, value | {"status": "waiting"})
            return
        await self._publish(sig, value)
        taken = {
            *(cs.get("banned_champion_ids") or []),
            *(p["champion_id"] for p in partners if p["champion_id"]),
        }
        errors = 0
        if partner:
            try:
                pdata = await self._data(partner)
                value["duos_for_me"] = _duos(pdata.duos, taken | ({me} if me else set()))
                value["source"] = pdata.source
            except ProviderUnavailable:
                errors += 1
        if me:
            try:
                mdata = await self._data(me)
                value["duos_for_partner"] = _duos(mdata.duos, taken | {me})
                value["augments"] = _augments(mdata)
                value["items"] = mdata.items.model_dump()
                value["source"] = mdata.source
            except ProviderUnavailable:
                errors += 1
        asked = int(bool(partner)) + int(bool(me))
        status = "error" if errors == asked else "ready"
        error = "Sem dados da Arena na fonte." if status == "error" else None
        await self._publish(sig, value | {"status": status, "error": error})

    async def _publish(self, sig: tuple[Any, ...], value: dict[str, Any]) -> None:
        if sig == self._sig:
            await self.ctx.state.set_slice("arena", value)

    async def _title(self, champion_id: int) -> str:
        name = str(champion_id)
        patch = self.ctx.state.snapshot.connection.patch
        if self.static is not None and patch:
            with contextlib.suppress(ProviderError):
                name = (await self.static.load(patch)).champion(champion_id).name
        return f"{name} Arena"

    async def _import(self, cs: dict[str, Any], champion_id: int) -> None:
        try:
            data = await self._data(champion_id)
        except ProviderUnavailable as e:
            log.info("arena.item_set_unavailable", champion_id=champion_id, error=str(e))
            self._imported.discard((str(cs.get("id")), champion_id))
            return
        if not any(data.items.model_dump().values()):
            return
        title = await self._title(champion_id)
        params = {
            "champion_id": champion_id,
            "position": "arena",
            "title": title,
            "item_set": build_arena_item_set(champion_id, title, data),
        }
        key = f"{cs.get('id')}:{champion_id}:arena:items"
        with contextlib.suppress(ActionRejectedError):  # ja auditado e publicado
            await self.pipeline.submit(Proposal("item_sets", "feature", params, key))
