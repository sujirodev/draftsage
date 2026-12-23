# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
from __future__ import annotations

import asyncio

import pytest

from draftsage.core.bus import EventBus
from draftsage.core.events import ConfigChanged, StatePatch


def patch(slice_: str, rev: int) -> StatePatch:
    return StatePatch(slice=slice_, value={"rev": rev}, rev=rev)


@pytest.mark.asyncio
async def test_entrega_por_topico_e_em_ordem() -> None:
    bus = EventBus()
    cfg = bus.subscribe(["config.changed"])
    todos = bus.subscribe()
    await bus.publish(ConfigChanged(keys=["a"]))
    await bus.publish(patch("gameflow", 1))
    await bus.publish(ConfigChanged(keys=["b"]))
    assert cfg.qsize() == 2
    assert (await cfg.get()) == ConfigChanged(keys=["a"])
    assert (await cfg.get()) == ConfigChanged(keys=["b"])
    assert [e.topic for e in [await todos.get() for _ in range(3)]] == [
        "config.changed",
        "state.patch",
        "config.changed",
    ]


@pytest.mark.asyncio
async def test_estado_coalesce_ultimo_vence_por_fatia() -> None:
    bus = EventBus()
    sub = bus.subscribe(["state.patch"])
    await bus.publish(patch("champ_select", 1))
    await bus.publish(patch("gameflow", 2))
    await bus.publish(patch("champ_select", 3))
    assert sub.qsize() == 2
    first = await sub.get()
    assert isinstance(first, StatePatch) and first.slice == "champ_select" and first.rev == 3
    assert sub.coalesced == 1


@pytest.mark.asyncio
async def test_estado_cheio_descarta_mais_antigo() -> None:
    bus = EventBus()
    sub = bus.subscribe(["state.patch"], maxsize=2)
    await bus.publish(patch("a", 1))
    await bus.publish(patch("b", 2))
    await bus.publish(patch("c", 3))
    assert sub.dropped == 1
    got = [await sub.get(), await sub.get()]
    assert [e.slice for e in got if isinstance(e, StatePatch)] == ["b", "c"]


@pytest.mark.asyncio
async def test_comando_faz_backpressure_e_nao_descarta() -> None:
    bus = EventBus(backpressure_timeout=2)
    sub = bus.subscribe(maxsize=1)
    await bus.publish(ConfigChanged(keys=["1"]))
    pub = asyncio.create_task(bus.publish(ConfigChanged(keys=["2"])))
    await asyncio.sleep(0.01)
    assert not pub.done()
    assert (await sub.get()) == ConfigChanged(keys=["1"])
    await asyncio.wait_for(pub, 1)
    assert (await sub.get()) == ConfigChanged(keys=["2"])
    assert sub.dropped == 0


@pytest.mark.asyncio
async def test_comando_estoura_timeout_e_conta() -> None:
    bus = EventBus(backpressure_timeout=0.05)
    sub = bus.subscribe(maxsize=1)
    await bus.publish(ConfigChanged(keys=["1"]))
    await bus.publish(ConfigChanged(keys=["2"]))
    assert sub.dropped == 1
    assert bus.dropped == 1


@pytest.mark.asyncio
async def test_debounce_entrega_so_o_ultimo() -> None:
    bus = EventBus(debounce={"state.patch": 0.05})
    sub = bus.subscribe()
    for i in range(5):
        await bus.publish(patch("champ_select", i))
    assert sub.qsize() == 0
    ev = await asyncio.wait_for(sub.get(), 1)
    assert isinstance(ev, StatePatch) and ev.rev == 4
    assert sub.qsize() == 0
    bus.close()


@pytest.mark.asyncio
async def test_unsubscribe_e_iteracao() -> None:
    bus = EventBus()
    with bus.subscribe() as sub:
        await bus.publish(ConfigChanged(keys=["x"]))
        async for ev in sub:
            assert ev == ConfigChanged(keys=["x"])
            break
    await bus.publish(ConfigChanged(keys=["y"]))
    assert sub.qsize() == 0
