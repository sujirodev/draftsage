# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Auto-ban e auto-lock (RF-19), desligados por padrao e so com ack.

Age so na action do jogador local em andamento, perto do fim do prazo
(`adjusted_time_left_ms - act_before_end_ms`). Prefere o hover atual; sem hover, a lista de
prioridade da config. Quem escreve e o pipeline (validacao + PolicyGuard).
"""

from __future__ import annotations

import contextlib
from typing import Any

import structlog

from draftsage.core.supervisor import Context
from draftsage.features.actions import ActionPipeline, ActionRejectedError, Proposal
from draftsage.features.registry import Registry
from draftsage.features.tasks import TaskSet
from draftsage.lcu.gateway import LcuGateway, LcuNotConnected
from draftsage.lcu.http import LcuUnavailable

log = structlog.stdlib.get_logger(__name__)

FEATURE = {"ban": "auto_ban", "pick": "auto_lock"}
KIND = {"ban": "ban", "pick": "lock"}
LIST_URI = {
    "ban": "/lol-champ-select/v1/bannable-champion-ids",
    "pick": "/lol-champ-select/v1/pickable-champion-ids",
}


class PickBanAuto:
    def __init__(
        self,
        ctx: Context,
        registry: Registry,
        pipeline: ActionPipeline,
        gateway: LcuGateway,
        tasks: TaskSet,
    ) -> None:
        self.ctx = ctx
        self.registry = registry
        self.pipeline = pipeline
        self.gateway = gateway
        self.tasks = tasks
        self._scheduled: set[tuple[str, int]] = set()

    def on_champ_select(self, cs: dict[str, Any] | None) -> None:
        action = (cs or {}).get("my_action")
        if not cs or not action or not action.get("is_in_progress") or cs.get("locked"):
            return
        atype = action.get("type")
        if atype not in FEATURE or not self.registry.active(FEATURE[atype]):
            return
        key = (str(cs["id"]), int(action["id"]))
        if key in self._scheduled:
            return
        self._scheduled.add(key)
        left = int((cs.get("timer") or {}).get("adjusted_time_left_ms") or 0)
        margin = self.ctx.settings.features.pick_ban_auto_opts.act_before_end_ms
        delay_ms = max(0, left - margin)
        log.info("pick_ban_auto.scheduled", type=atype, action_id=key[1], delay_ms=delay_ms)
        self.tasks.spawn(self._act(key, atype, delay_ms / 1000), f"auto_{atype}")

    async def _act(self, key: tuple[str, int], atype: str, delay_s: float) -> None:
        await self.ctx.clock.sleep(delay_s)
        cs = self.ctx.state.snapshot.champ_select
        action = (cs or {}).get("my_action") or {}
        if not cs or (str(cs["id"]), action.get("id")) != key or not action.get("is_in_progress"):
            log.info("pick_ban_auto.skipped", type=atype, reason="action_over")
            return
        if not self.registry.active(FEATURE[atype]):
            log.info("pick_ban_auto.skipped", type=atype, reason="feature_inactive")
            return
        champion = await self._choose(cs, atype)
        if not champion:
            log.info("pick_ban_auto.skipped", type=atype, reason="no_champion")
            return
        p = Proposal(
            KIND[atype],  # type: ignore[arg-type]
            "feature",
            {"champion_id": champion, "action_id": key[1], "champ_select_id": key[0]},
            f"{key[0]}:{key[1]}:{KIND[atype]}",
        )
        with contextlib.suppress(ActionRejectedError):  # ja auditado e publicado
            await self.pipeline.submit(p)

    async def _choose(self, cs: dict[str, Any], atype: str) -> int:
        try:
            r = await self.gateway.get(LIST_URI[atype])
        except (LcuNotConnected, LcuUnavailable):
            return 0
        allowed = set(r.body) if r.ok and isinstance(r.body, list) else set()
        taken = (
            set(cs.get("ally_champion_ids") or [])
            | set(cs.get("enemy_champion_ids") or [])
            | set(cs.get("banned_champion_ids") or [])
        )
        hover = int(cs["my_action"].get("champion_id") or 0)
        opts = self.ctx.settings.features.pick_ban_auto_opts
        if atype == "ban":
            priority = list(opts.ban_priority)
        else:
            priority = list(opts.pick_priority.get(cs.get("my_position") or "", []))
        for c in ([hover] if hover else []) + priority:
            if c in allowed and c not in taken:
                return c
        return 0
