# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Auto-accept (RF-18), desligado por padrao: aceita o ready-check apos um atraso sorteado.

O atraso e uniforme entre `min_delay_ms` e `min(max_delay_ms, restante - safety_margin_ms)`,
onde `restante` sai do campo `timer` (segundos ja passados) do ready-check, que dura ~12 s.
"""

from __future__ import annotations

import random
from typing import Any

import structlog

from draftsage.core.supervisor import Context
from draftsage.features.actions import ActionPipeline, ActionRejectedError, Proposal
from draftsage.features.registry import Registry
from draftsage.features.tasks import TaskSet
from draftsage.lcu.gateway import LcuGateway

log = structlog.stdlib.get_logger(__name__)

URI = "/lol-matchmaking/v1/ready-check"
READY_CHECK_WINDOW_MS = 12_000


async def apply_accept(p: Proposal, gw: LcuGateway) -> dict[str, Any]:
    await gw.write("POST", f"{URI}/accept", None, kind="accept")
    return {}


def _pending(data: Any) -> bool:
    return (
        isinstance(data, dict)
        and data.get("state") == "InProgress"
        and data.get("playerResponse") == "None"
    )


def skip_reason(data: Any) -> str:
    """Por que o ready-check deixou de estar pendente antes do aceite."""
    info = data if isinstance(data, dict) else {}
    response = info.get("playerResponse")
    if response == "Accepted":
        return "already_accepted"
    if response == "Declined":
        return "declined"
    return "ready_check_over"


def _elapsed_ms(data: Any) -> int:
    timer = data.get("timer") if isinstance(data, dict) else None
    if isinstance(timer, int | float) and not isinstance(timer, bool) and timer > 0:
        return int(timer * 1000)
    return 0


def pick_delay_ms(
    min_ms: int, max_ms: int, margin_ms: int, elapsed_ms: int, rng: random.Random
) -> int:
    """Sorteia o atraso sem passar de `janela - margem` (pode ficar abaixo do minimo)."""
    limit = READY_CHECK_WINDOW_MS - elapsed_ms - margin_ms
    hi = min(max_ms, limit)
    if hi <= min_ms:
        return max(0, hi)
    return round(rng.uniform(min_ms, hi))


class AutoAccept:
    def __init__(
        self,
        ctx: Context,
        registry: Registry,
        pipeline: ActionPipeline,
        tasks: TaskSet,
        rng: random.Random | None = None,
    ) -> None:
        self.ctx = ctx
        self.registry = registry
        self.pipeline = pipeline
        self.tasks = tasks
        self._rng = rng or random.Random()  # noqa: S311 - atraso humano, nao e criptografia
        self._last: Any = None
        self._episode = 0

    def on_ready_check(self, data: Any) -> None:
        was = _pending(self._last)
        self._last = data
        now = _pending(data)
        if now != was:
            info = data if isinstance(data, dict) else {}
            log.info(
                "auto_accept.ready_check",
                state=info.get("state"),
                player_response=info.get("playerResponse"),
                timer=info.get("timer"),
            )
        if not now or was:
            return
        self._episode += 1
        if not self.registry.active("auto_accept"):
            self._skip(self._episode, "feature_inactive")
            return
        opts = self.ctx.settings.features.auto_accept_opts
        delay = pick_delay_ms(
            opts.min_delay_ms,
            opts.max_delay_ms,
            opts.safety_margin_ms,
            _elapsed_ms(data),
            self._rng,
        )
        log.info("auto_accept.scheduled", episode=self._episode, delay_ms=delay)
        self.tasks.spawn(self._publish(self._episode, "scheduled", None, delay), "auto_accept")
        self.tasks.spawn(self._accept(self._episode, delay), "auto_accept")

    def _skip(self, episode: int, reason: str) -> None:
        log.info("auto_accept.skipped", reason=reason, episode=episode)
        self.tasks.spawn(self._publish(episode, "skipped", reason), "auto_accept")

    async def _publish(
        self, episode: int, outcome: str, reason: str | None, delay_ms: int | None = None
    ) -> None:
        """Fatia `auto_accept` com a ultima decisao, para o painel (AJ-10)."""
        last = {
            "episode": episode,
            "outcome": outcome,
            "reason": reason,
            "delay_ms": delay_ms,
            "at": self.ctx.clock.now().isoformat(),
        }
        await self.ctx.state.set_slice("auto_accept", {"last": last})

    async def _accept(self, episode: int, delay_ms: int) -> None:
        await self.ctx.clock.sleep(delay_ms / 1000)
        if episode != self._episode or not _pending(self._last):
            reason = "ready_check_over" if episode != self._episode else skip_reason(self._last)
            log.info("auto_accept.skipped", reason=reason, episode=episode)
            await self._publish(episode, "skipped", reason, delay_ms)
            return
        p = Proposal("accept", "feature", {}, f"rc:{episode}")
        try:
            await self.pipeline.submit(p)
        except ActionRejectedError as e:  # ja auditado, logado e publicado como action.rejected
            await self._publish(episode, "rejected", e.code, delay_ms)
            return
        await self._publish(episode, "accepted", None, delay_ms)
