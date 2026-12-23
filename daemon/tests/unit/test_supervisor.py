# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
from __future__ import annotations

import asyncio
import random

import pytest

from draftsage.config.settings import Paths, Settings
from draftsage.core.clock import FakeClock
from draftsage.core.supervisor import Context, Supervisor, backoff_delay


def make_ctx(clock: FakeClock, paths: Paths) -> Context:
    return Context(settings=Settings(), paths=paths, clock=clock)


class Flaky:
    def __init__(self, name: str, fail_times: int) -> None:
        self.name = name
        self.fail_times = fail_times
        self.calls = 0

    async def run(self, ctx: Context) -> None:
        self.calls += 1
        if self.calls <= self.fail_times:
            raise RuntimeError(f"falha {self.calls}")
        await asyncio.Event().wait()


class Done:
    name = "done"

    def __init__(self) -> None:
        self.calls = 0

    async def run(self, ctx: Context) -> None:
        self.calls += 1


def test_backoff_cresce_com_teto_e_jitter() -> None:
    rng = random.Random(1)
    for failures, full in [(1, 0.5), (2, 1.0), (3, 2.0), (10, 60.0), (30, 60.0)]:
        d = backoff_delay(failures, 0.5, 60.0, rng)
        assert full / 2 <= d <= full


@pytest.mark.asyncio
async def test_servico_que_falha_reinicia_com_backoff_sem_derrubar_outro(paths: Paths) -> None:
    clock = FakeClock()
    flaky = Flaky("flaky", fail_times=3)
    stable = Flaky("stable", fail_times=0)
    sup = Supervisor(make_ctx(clock, paths), [flaky, stable], base_delay=1, max_delay=60)
    task = asyncio.create_task(sup.run())
    for _ in range(10):
        await asyncio.sleep(0)
    assert flaky.calls == 1 and stable.calls == 1
    assert sup.status["flaky"].restarts == 1
    assert sup.status["flaky"].last_error == "RuntimeError: falha 1"
    await clock.advance(1)  # 1a espera: entre 0,5 e 1 s
    assert flaky.calls == 2
    await clock.advance(2)  # 2a espera: entre 1 e 2 s
    assert flaky.calls == 3
    await clock.advance(4)  # 3a espera: entre 2 e 4 s
    assert flaky.calls == 4
    assert sup.status["flaky"].running and sup.status["stable"].running
    assert stable.calls == 1
    sup.stop()
    await asyncio.wait_for(task, 1)


@pytest.mark.asyncio
async def test_servico_que_termina_nao_reinicia(paths: Paths) -> None:
    done = Done()
    sup = Supervisor(make_ctx(FakeClock(), paths), [done])
    task = asyncio.create_task(sup.run())
    for _ in range(5):
        await asyncio.sleep(0)
    assert done.calls == 1 and not sup.status["done"].running
    sup.stop()
    await asyncio.wait_for(task, 1)


@pytest.mark.asyncio
async def test_supervisor_vazio_espera_stop(paths: Paths) -> None:
    sup = Supervisor(make_ctx(FakeClock(), paths))
    task = asyncio.create_task(sup.run())
    await asyncio.sleep(0.01)
    assert not task.done()
    sup.stop()
    await asyncio.wait_for(task, 1)
