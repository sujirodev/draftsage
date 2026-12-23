# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from draftsage.core.bus import EventBus
from draftsage.core.events import StatePatch
from draftsage.core.state import ConnectionSlice, StateSnapshot, StateStore


def test_snapshot_inicial() -> None:
    s = StateSnapshot()
    assert s.rev == 0
    assert s.connection.state == "waiting_client"
    assert s.gameflow.phase == "None"
    assert s.builds == {"current": None, "status": "idle"}


@pytest.mark.asyncio
async def test_rev_monotono_e_patch_publicado() -> None:
    bus = EventBus()
    sub = bus.subscribe(["state.patch"])
    store = StateStore(bus)
    p = await store.set_slice("gameflow", {"phase": "ChampSelect"})
    assert p is not None and p.rev == 1 and p.value == {"phase": "ChampSelect"}
    assert store.snapshot.gameflow.phase == "ChampSelect"
    assert (await sub.get()) == StatePatch(slice="gameflow", value={"phase": "ChampSelect"}, rev=1)
    p2 = await store.set_slice("connection", ConnectionSlice(state="connecting"))
    assert p2 is not None and p2.rev == 2


@pytest.mark.asyncio
async def test_sem_mudanca_nao_incrementa() -> None:
    store = StateStore()
    await store.set_slice("gameflow", {"phase": "Lobby"})
    assert await store.set_slice("gameflow", {"phase": "Lobby"}) is None
    assert store.rev == 1


@pytest.mark.asyncio
async def test_reducer_com_varias_fatias_usa_um_rev() -> None:
    store = StateStore()

    def reducer(s: StateSnapshot) -> dict[str, Any]:
        return {"gameflow": {"phase": "Lobby"}, "champ_select": None, "health": {"lcu": "ok"}}

    patches = await store.apply(reducer)
    assert [p.slice for p in patches] == ["gameflow", "health"]
    assert {p.rev for p in patches} == {1}
    assert store.rev == 1


@pytest.mark.asyncio
async def test_snapshot_antigo_nao_muda() -> None:
    store = StateStore()
    old = store.snapshot
    await store.set_slice("champ_select", {"id": "a"})
    assert old.champ_select is None
    assert store.snapshot.champ_select == {"id": "a"}
    with pytest.raises(ValidationError):
        old.rev = 5  # type: ignore[misc]


@pytest.mark.asyncio
async def test_fatia_desconhecida_ou_invalida() -> None:
    store = StateStore()
    with pytest.raises(KeyError):
        await store.set_slice("rev", 9)
    with pytest.raises(ValidationError):
        await store.set_slice("connection", {"state": "voando"})
    assert store.rev == 0
