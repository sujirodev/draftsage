# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
from __future__ import annotations

import asyncio

import pytest

from draftsage.core.clock import FakeClock, RealClock


@pytest.mark.asyncio
async def test_fake_clock_acorda_em_ordem() -> None:
    clock = FakeClock()
    woke: list[str] = []

    async def sleeper(name: str, s: float) -> None:
        await clock.sleep(s)
        woke.append(name)

    t1 = asyncio.create_task(sleeper("b", 2))
    t2 = asyncio.create_task(sleeper("a", 1))
    await asyncio.sleep(0)
    assert clock.pending == 2
    await clock.advance(1.5)
    assert woke == ["a"]
    assert clock.monotonic() == 1.5
    await clock.advance(1)
    assert woke == ["a", "b"]
    await asyncio.gather(t1, t2)
    assert (clock.now() - FakeClock().now()).total_seconds() == 2.5


@pytest.mark.asyncio
async def test_real_clock() -> None:
    c = RealClock()
    t0 = c.monotonic()
    await c.sleep(0.01)
    assert c.monotonic() > t0
    assert c.now().tzinfo is not None
