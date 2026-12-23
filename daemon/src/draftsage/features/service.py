# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Servico `features`: despacha estado e eventos da LCU para as features inscritas."""

from __future__ import annotations

import structlog

from draftsage.core.events import LcuApiEvent, StatePatch
from draftsage.core.supervisor import Context
from draftsage.features.auto_accept import URI as READY_CHECK_URI
from draftsage.features.auto_accept import AutoAccept
from draftsage.features.auto_import import AutoImport
from draftsage.features.invites import URI as INVITES_URI
from draftsage.features.invites import InviteAccept
from draftsage.features.matchup import MatchupFeature
from draftsage.features.pick_ban_auto import PickBanAuto
from draftsage.features.pick_ban_suggest import PickBanSuggest
from draftsage.features.registry import Registry
from draftsage.features.tasks import TaskSet
from draftsage.lcu.connector import URI_PHASE

log = structlog.stdlib.get_logger(__name__)


class FeatureService:
    name = "features"

    def __init__(
        self,
        registry: Registry,
        auto_accept: AutoAccept,
        auto_import: AutoImport,
        pick_ban_auto: PickBanAuto,
        suggest: PickBanSuggest,
        tasks: TaskSet,
        matchup: MatchupFeature | None = None,
        invites: InviteAccept | None = None,
    ) -> None:
        self.registry = registry
        self.auto_accept = auto_accept
        self.auto_import = auto_import
        self.pick_ban_auto = pick_ban_auto
        self.suggest = suggest
        self.tasks = tasks
        self.matchup = matchup
        self.invites = invites
        if matchup is not None:
            matchup.position_listeners += [auto_import.on_champ_select, suggest.on_champ_select]

    async def run(self, ctx: Context) -> None:
        with ctx.bus.subscribe(["state.patch", "lcu.event"]) as sub:
            await self.registry.publish()
            try:
                async for ev in sub:
                    try:
                        await self._dispatch(ev)
                    except Exception:
                        log.exception("features.dispatch_failed", topic=ev.topic)
            finally:
                await self.tasks.cancel_all()

    async def _dispatch(self, ev: object) -> None:
        if isinstance(ev, StatePatch):
            if ev.slice == "champ_select":
                self.auto_import.on_champ_select(ev.value)
                self.pick_ban_auto.on_champ_select(ev.value)
                self.suggest.on_champ_select(ev.value)
                if self.matchup is not None:
                    self.matchup.on_champ_select(ev.value)
            elif ev.slice == "connection":
                await self.registry.publish()  # regiao muda blocked_reason (KR)
        elif isinstance(ev, LcuApiEvent) and ev.uri == READY_CHECK_URI:
            self.auto_accept.on_ready_check(None if ev.event_type == "Delete" else ev.data)
        elif isinstance(ev, LcuApiEvent) and self.invites is not None:
            if ev.uri == INVITES_URI:
                await self.invites.on_invitations(None if ev.event_type == "Delete" else ev.data)
            elif ev.uri == URI_PHASE:
                await self.invites.on_phase(ev.data)
