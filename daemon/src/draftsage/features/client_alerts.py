# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Servico `alerts`: detecta situacoes anomalas do client e avisa o painel.

Publica `toast` no bus e mantem os alertas ativos em `health.alerts`. So observa: nunca
reconecta, nunca fecha o jogo e nunca escreve na LCU (isso seria agir em nome do usuario).
"""

from __future__ import annotations

import asyncio
import math
from collections.abc import Callable
from typing import Any

import structlog

from draftsage.core.events import ActionRejected, Event, StatePatch, Toast
from draftsage.core.supervisor import Context
from draftsage.lcu.discovery import game_running

log = structlog.stdlib.get_logger(__name__)

ALERTS: dict[str, tuple[str, str]] = {
    "reconnect_pending": (
        "error",
        "Partida pendente: o client esta em Reconectar e o jogo nao esta aberto. Clique em "
        "Reconectar no client para voltar a partida (em sala de treino, depois feche o jogo "
        "pelo menu). O draftsage nao faz isso sozinho.",
    ),
    "lcu_lost_champ_select": (
        "error",
        "A conexao com o client caiu durante a selecao de campeoes. O draftsage tenta "
        "reconectar sozinho; confira runas e feiticos antes de travar.",
    ),
}
RECONNECTED = "Conexao com o client restabelecida."

KIND_LABEL = {
    "hover": "Hover",
    "ban": "Banir automaticamente",
    "lock": "Travar automaticamente",
    "accept": "Aceitar partida",
    "runes": "Runas",
    "spells": "Feiticos",
    "item_sets": "Item sets",
}
# Recusas que viram toast. As do usuario ja voltam na resposta REST; so as de gravacao
# merecem toast extra. As das automacoes nao tem resposta REST, entao avisamos mais.
USER_CODES = frozenset({"no_rune_page_slot", "internal"})
AUTOMATION_CODES = USER_CODES | {"lcu_disconnected", "policy_blocked"}


class ClientAlerts:
    name = "alerts"

    def __init__(
        self,
        game_running: Callable[[], bool] = game_running,
        *,
        reconnect_grace_s: float = 10.0,
        tick_s: float = 2.0,
        repeat_s: float = 30.0,
    ) -> None:
        self.game_running = game_running
        self.reconnect_grace_s = reconnect_grace_s
        self.tick_s = tick_s
        self.repeat_s = repeat_s
        self.alerts: dict[str, dict[str, Any]] = {}
        self.toasts = 0
        self._phase = "None"
        self._connected = False
        self._in_cs = False
        self._reconnect_since: float | None = None
        self._last_toast: dict[str, float] = {}

    async def run(self, ctx: Context) -> None:
        with ctx.bus.subscribe(["state.patch", "action.rejected"]) as sub:
            snap = ctx.state.snapshot
            self._connected = snap.connection.state == "connected"
            self._in_cs = snap.champ_select is not None
            self._set_phase(ctx, snap.gameflow.phase)
            async with asyncio.TaskGroup() as tg:
                tg.create_task(self._ticker(ctx))
                async for ev in sub:
                    try:
                        await self._on_event(ctx, ev)
                    except Exception:
                        log.exception("alerts.dispatch_failed", topic=ev.topic)

    def _set_phase(self, ctx: Context, phase: str) -> None:
        self._phase = phase
        if phase != "Reconnect":
            self._reconnect_since = None
        elif self._reconnect_since is None:
            self._reconnect_since = ctx.clock.monotonic()

    async def _on_event(self, ctx: Context, ev: Event) -> None:
        if isinstance(ev, ActionRejected):
            await self._on_rejected(ctx, ev)
            return
        if not isinstance(ev, StatePatch):
            return
        if ev.slice == "connection":
            connected = isinstance(ev.value, dict) and ev.value.get("state") == "connected"
            if self._connected and not connected and self._in_cs:
                await self._raise(ctx, "lcu_lost_champ_select")
            elif connected and not self._connected and "lcu_lost_champ_select" in self.alerts:
                await self._clear(ctx, "lcu_lost_champ_select")
                await self._toast(ctx, "info", RECONNECTED)
            self._connected = connected
        elif ev.slice == "gameflow":
            phase = ev.value.get("phase") if isinstance(ev.value, dict) else None
            self._set_phase(ctx, phase if isinstance(phase, str) else "None")
            if self._phase != "Reconnect":
                await self._clear(ctx, "reconnect_pending")
        elif ev.slice == "champ_select":
            self._in_cs = ev.value is not None

    async def _ticker(self, ctx: Context) -> None:
        while True:
            await ctx.clock.sleep(self.tick_s)
            try:
                await self._check_reconnect(ctx)
            except Exception:
                log.exception("alerts.check_failed")

    async def _check_reconnect(self, ctx: Context) -> None:
        """Reconnect sem o jogo aberto por mais de `reconnect_grace_s` = partida pendente."""
        if self._phase != "Reconnect" or self._reconnect_since is None:
            return
        if await asyncio.to_thread(self.game_running):
            self._reconnect_since = ctx.clock.monotonic()
            await self._clear(ctx, "reconnect_pending")
        elif ctx.clock.monotonic() - self._reconnect_since >= self.reconnect_grace_s:
            await self._raise(ctx, "reconnect_pending")

    async def _on_rejected(self, ctx: Context, ev: ActionRejected) -> None:
        codes = USER_CODES if ev.origin == "user" else AUTOMATION_CODES
        if ev.reason_code not in codes:
            return
        now = ctx.clock.monotonic()
        if now - self._last_toast.get(ev.reason_code, -math.inf) < self.repeat_s:
            return
        self._last_toast[ev.reason_code] = now
        await self._toast(ctx, "error", f"{KIND_LABEL.get(ev.kind, ev.kind)}: {ev.message}")

    async def _raise(self, ctx: Context, code: str) -> None:
        if code in self.alerts:
            return
        level, message = ALERTS[code]
        since = ctx.clock.now().isoformat().replace("+00:00", "Z")
        self.alerts[code] = {"code": code, "level": level, "message": message, "since": since}
        log.warning("alerts.raised", code=code)
        await self._publish(ctx)
        await self._toast(ctx, level, message)

    async def _clear(self, ctx: Context, code: str) -> None:
        if self.alerts.pop(code, None) is None:
            return
        log.info("alerts.cleared", code=code)
        await self._publish(ctx)

    async def _publish(self, ctx: Context) -> None:
        health = {**ctx.state.snapshot.health, "alerts": list(self.alerts.values())}
        await ctx.state.set_slice("health", health)

    async def _toast(self, ctx: Context, level: str, message: str) -> None:
        self.toasts += 1
        await ctx.bus.publish(Toast(level=level, message=message))
