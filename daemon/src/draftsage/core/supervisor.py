# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Supervisor: cada servico em laco de reinicio isolado com backoff exponencial + jitter."""

from __future__ import annotations

import asyncio
import random
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

import structlog

from draftsage.config.settings import Paths, Settings
from draftsage.core.bus import EventBus
from draftsage.core.clock import Clock, RealClock
from draftsage.core.state import StateStore

log = structlog.stdlib.get_logger(__name__)


@dataclass
class Context:
    settings: Settings
    paths: Paths
    bus: EventBus = field(default_factory=EventBus)
    clock: Clock = field(default_factory=RealClock)
    state: StateStore = field(init=False)

    def __post_init__(self) -> None:
        self.state = StateStore(self.bus)


class Service(Protocol):
    name: str

    async def run(self, ctx: Context) -> None: ...


@dataclass
class ServiceStatus:
    running: bool = False
    restarts: int = 0
    last_error: str | None = None


def backoff_delay(failures: int, base: float, cap: float, rng: random.Random) -> float:
    """Exponencial com teto e jitter "equal" (metade fixa, metade aleatoria)."""
    d = min(cap, base * (2 ** max(0, failures - 1)))
    return d / 2 + rng.uniform(0, d / 2)


class Supervisor:
    def __init__(
        self,
        ctx: Context,
        services: Sequence[Service] = (),
        *,
        base_delay: float = 0.5,
        max_delay: float = 60.0,
        rng: random.Random | None = None,
    ) -> None:
        self.ctx = ctx
        self.services = list(services)
        self.base_delay = base_delay
        self.max_delay = max_delay
        self._rng = rng or random.Random()  # noqa: S311 - jitter, nao e criptografia
        self._stop = asyncio.Event()
        self.status: dict[str, ServiceStatus] = {s.name: ServiceStatus() for s in self.services}

    def stop(self) -> None:
        self._stop.set()

    @property
    def stopping(self) -> bool:
        return self._stop.is_set()

    async def run(self) -> None:
        """Roda ate stop(); cancela os servicos na saida."""
        log.info("supervisor.start", services=[s.name for s in self.services])
        async with asyncio.TaskGroup() as tg:
            tasks = [tg.create_task(self._keep(s), name=s.name) for s in self.services]
            await self._stop.wait()
            for t in tasks:
                t.cancel()
        log.info("supervisor.stop")

    async def _keep(self, svc: Service) -> None:
        st = self.status[svc.name]
        clock = self.ctx.clock
        failures = 0
        while not self.stopping:
            started = clock.monotonic()
            st.running = True
            try:
                await svc.run(self.ctx)
            except Exception as e:
                st.running = False
                st.last_error = f"{type(e).__name__}: {e}"
                if clock.monotonic() - started >= self.max_delay:
                    failures = 0
                failures += 1
                st.restarts += 1
                delay = backoff_delay(failures, self.base_delay, self.max_delay, self._rng)
                log.exception("supervisor.service_failed", service=svc.name, retry_in_s=delay)
                await clock.sleep(delay)
                continue
            st.running = False
            log.info("supervisor.service_done", service=svc.name)
            return
